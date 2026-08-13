import os
import json
import subprocess
from faster_whisper import WhisperModel
from typing import List, Dict, Any

def get_audio_channels(input_file: str) -> int:
    cmd = [
        "ffprobe", "-v", "error", "-select_streams", "a:0",
        "-show_entries", "stream=channels", "-of", "default=noprint_wrappers=1:nokey=1",
        input_file
    ]
    result = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    try:
        return int(result.stdout.strip())
    except ValueError:
        return 1

def extract_channel(input_file: str, channel_idx: int, output_file: str):
    cmd = [
        "ffmpeg", "-y", "-i", input_file,
        "-af", f"pan=mono|c0=c{channel_idx}",
        output_file
    ]
    subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

def format_time(seconds: float) -> str:
    m, s = divmod(seconds, 60)
    h, m = divmod(m, 60)
    return f"{int(h):02d}:{int(m):02d}:{s:06.3f}"

def transcribe_file(input_file: str, output_script: str, output_ref: str, model_size: str = "base"):
    channels = get_audio_channels(input_file)
    print(f"Detected {channels} channels in {input_file}.")
    
    model = WhisperModel(model_size, device="cpu", compute_type="int8") # Use GPU if available, fallback to CPU
    
    all_blocks = []
    word_reference = {}
    
    block_id_counter = 1
    
    for ch in range(channels):
        temp_wav = f"temp_ch_{ch}.wav"
        print(f"Extracting channel {ch} to {temp_wav}...")
        extract_channel(input_file, ch, temp_wav)
        
        print(f"Transcribing channel {ch}...")
        segments, info = model.transcribe(temp_wav, beam_size=5, word_timestamps=True)
        
        for segment in segments:
            block_id = f"ID:{block_id_counter:04d}"
            block_id_counter += 1
            
            # Identify filler words conceptually by wrapping them.
            # In a full implementation, you'd check segment.words against a filler list.
            # Here we just pass the words along.
            
            words_data = []
            block_text_parts = []
            for w in segment.words:
                word_text = w.word.strip()
                # Basic filler word highlight example
                if word_text.lower() in ["um", "uh", "like", "you know"]:
                    word_text = f"{{{word_text}}}"
                
                block_text_parts.append(word_text)
                words_data.append({
                    "word": word_text,
                    "start": w.start,
                    "end": w.end
                })
                
            block_text = " ".join(block_text_parts)
            
            all_blocks.append({
                "id": block_id,
                "track": ch,
                "start": segment.start,
                "end": segment.end,
                "text": block_text,
                "words": words_data
            })
            
            word_reference[block_id] = {
                "track": ch,
                "words": words_data
            }
            
        if os.path.exists(temp_wav):
            os.remove(temp_wav)
            
    # Sort blocks globally by start time
    all_blocks.sort(key=lambda x: x["start"])
    
    print(f"Writing {output_script}...")
    with open(output_script, "w", encoding="utf-8") as f:
        for b in all_blocks:
            t_start = format_time(b['start'])
            t_end = format_time(b['end'])
            f.write(f"[{b['id']}] [{t_start} -> {t_end}] Track {b['track']}: {b['text']}\n")
            
    print(f"Writing {output_ref}...")
    with open(output_ref, "w", encoding="utf-8") as f:
        json.dump(word_reference, f, indent=2)
        
    print("Transcription complete.")
