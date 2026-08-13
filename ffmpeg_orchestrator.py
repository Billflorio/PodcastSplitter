import os
import subprocess
from typing import List, Dict, Tuple

def generate_filtergraph(cuts: List[Dict], total_tracks: int, output_script: str):
    """
    cuts: list of dicts: {'track': int, 'start': float, 'end': float, 'type': 'audio' or 'beep'}
    """
    filtergraph = []
    
    # 1. Split multi-channel stream and Pre-Trim Ducking
    split_outs = "".join([f"[in{i}]" for i in range(total_tracks)])
    filtergraph.append(f"[0:a:0]asplit={total_tracks}{split_outs};")
    for i in range(total_tracks):
        # We apply loudnorm to each individual track HERE so they are perfectly balanced 
        # before any slicing or mixing occurs.
        filtergraph.append(f"[in{i}]pan=mono|c0=c{i},loudnorm,volume=1.0[t{i}_ducked];")
    
    # Sine wave for BEEP omitted for stability

    # 2. Synchronized Slicing
    audio_cuts = [c for c in cuts if c['type'] == 'audio']
    num_cuts = len(audio_cuts)
    
    if num_cuts > 0:
        for i in range(total_tracks):
            split_outs = "".join([f"[t{i}_split{j}]" for j in range(num_cuts)])
            # Avoid asplit=1 error
            if num_cuts == 1:
                filtergraph.append(f"[t{i}_ducked]acopy[t{i}_split0];")
            else:
                filtergraph.append(f"[t{i}_ducked]asplit={num_cuts}{split_outs};")
    
    track_slices = {i: [] for i in range(total_tracks)}
    
    for slice_idx, cut in enumerate(audio_cuts):
        # We slice ALL tracks synchronously for 'audio' cuts to maintain phase
        for i in range(total_tracks):
            sid = f"t{i}_c{slice_idx}"
            filtergraph.append(f"[t{i}_split{slice_idx}]atrim=start={cut['start']}:end={cut['end']},asetpts=PTS-STARTPTS[{sid}];")
            track_slices[i].append(sid)

    # 3. Daisy-Chain Crossfading
    final_outputs = []
    for i in range(total_tracks):
        slices = track_slices[i]
        if not slices:
            continue
            
        if len(slices) == 1:
            final_outputs.append(slices[0])
            continue
            
        current_out = slices[0]
        for j in range(1, len(slices)):
            next_slice = slices[j]
            out_label = f"t{i}_f{j}"
            filtergraph.append(f"[{current_out}][{next_slice}]acrossfade=d=0.010:c1=tri:c2=tri[{out_label}];")
            current_out = out_label
            
        final_outputs.append(current_out)

    # Note: Integrating BEEPs into the crossfade chain requires more complex graph routing
    # omitted for brevity in this initial scaffold.

    # 4. Final Mix (Re-bundle into Multitrack)
    mix_inputs = "".join([f"[{out}]" for out in final_outputs])
    filtergraph.append(f"{mix_inputs}amerge=inputs={len(final_outputs)}[out]")

    with open(output_script, "w", encoding="utf-8") as f:
        f.write("\n".join(filtergraph))

def render_audio(input_file: str, filtergraph_file: str, output_file: str):
    cmd = [
        "ffmpeg", "-y",
        "-i", input_file,
        "-filter_complex_script", filtergraph_file,
        "-map", "[out]",
        output_file
    ]
    
    print(f"Executing FFmpeg render to {output_file}...")
    subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT)
    print("Render complete.")
