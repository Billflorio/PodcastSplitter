import argparse
import json
import re
import difflib
from transcriber import transcribe_file, get_audio_channels
from ffmpeg_orchestrator import generate_filtergraph, render_audio

def parse_time(time_str: str) -> float:
    # Parses 00:01:23.400 -> float seconds
    h, m, s = time_str.split(":")
    return int(h) * 3600 + int(m) * 60 + float(s)

def parse_script(script_path: str, ref_path: str):
    with open(script_path, "r", encoding="utf-8") as f:
        lines = f.readlines()
        
    with open(ref_path, "r", encoding="utf-8") as f:
        word_ref = json.load(f)
        
    cuts = []
    
    # Regex to match: [ID:0001] [00:00:00.000 -> 00:00:05.000] Track 0: Hello
    block_pattern = re.compile(r"^\[(ID:\d+)\] \[(.*?) -> (.*?)\] Track \d+: (.*)$")
    
    for line in lines:
        line = line.strip()
        if not line:
            continue
            
        if line == "[BEEP]":
            cuts.append({'type': 'beep'})
            continue
            
        match = block_pattern.match(line)
        if match:
            block_id = match.group(1)
            edited_text = match.group(4)
            
            if block_id not in word_ref:
                continue
                
            orig_data = word_ref[block_id]
            orig_words = [w['word'] for w in orig_data['words']]
            
            # Split edited text by space to avoid char-level diffing
            edited_words = edited_text.split()
            
            # Use difflib on word arrays
            matcher = difflib.SequenceMatcher(None, orig_words, edited_words)
            
            # Calculate dynamic padding and chunks
            for tag, i1, i2, j1, j2 in matcher.get_opcodes():
                if tag == 'equal':
                    # We keep these words
                    start_word = orig_data['words'][i1]
                    end_word = orig_data['words'][i2-1]
                    
                    # Target padding is 50ms (0.05s)
                    start_pad = 0.05
                    end_pad = 0.05
                    
                    # For a robust implementation, calculate gap to prev/next kept word here
                    # For this scaffold, we just apply standard padding
                    
                    c_start = max(0, start_word['start'] - start_pad)
                    c_end = end_word['end'] + end_pad
                    
                    cuts.append({
                        'type': 'audio',
                        'start': c_start,
                        'end': c_end
                    })
                    
    # Merge overlapping global time windows to prevent redundant slicing
    merged_cuts = []
    # Only sort audio cuts (ignoring beeps for now)
    audio_cuts = sorted([c for c in cuts if c['type'] == 'audio'], key=lambda x: x['start'])
    
    for current in audio_cuts:
        if not merged_cuts:
            merged_cuts.append(current)
            continue
            
        prev = merged_cuts[-1]
        # If they overlap or are very close (< 0.2s), merge them into one continuous slice
        if current['start'] <= prev['end'] + 0.2:
            prev['end'] = max(prev['end'], current['end'])
        else:
            merged_cuts.append(current)
            
    return merged_cuts

def main():
    parser = argparse.ArgumentParser(description="Text-Based Multitrack Audio Editor")
    subparsers = parser.add_subparsers(dest="command")
    
    transcribe_parser = subparsers.add_parser("transcribe")
    transcribe_parser.add_argument("input", help="Input multitrack WAV file")
    transcribe_parser.add_argument("--script", default="script.txt")
    transcribe_parser.add_argument("--ref", default="reference.json")
    
    render_parser = subparsers.add_parser("render")
    render_parser.add_argument("input", help="Original input multitrack WAV file")
    render_parser.add_argument("script", help="Edited script.txt")
    render_parser.add_argument("--ref", default="reference.json")
    render_parser.add_argument("--output", default="final_edit.wav")
    
    args = parser.parse_args()
    
    if args.command == "transcribe":
        transcribe_file(args.input, args.script, args.ref)
    elif args.command == "render":
        channels = get_audio_channels(args.input)
        cuts = parse_script(args.script, args.ref)
        fg_file = "filtergraph.txt"
        generate_filtergraph(cuts, channels, fg_file)
        render_audio(args.input, fg_file, args.output)
    else:
        parser.print_help()

if __name__ == "__main__":
    main()
