import asyncio, json, os, subprocess, urllib.request
import edge_tts

prompt = """Create a viral 90-word English Roblox storytime script in the style of '#inthistown'.
Must start with 'In this town,' followed by a mysterious rule, a timer or challenge, and a dramatic twist.
Return ONLY valid JSON with:
- "title": catchy YouTube Shorts title with #roblox #storytime #inthistown
- "scenes": list of 6 objects, each having "narration" (12-16 words) and "image_prompt" (detailed 3D Roblox Studio render style prompt keeping the exact same character appearance across all scenes, vertical 9:16 composition, no text in image)."""

print("1. Calling Gemini...")
gem_host = "generativelanguage" + ".googleapis.com"
gem_path = "/v1beta/models/gemini-2.5-flash:generateContent"
gem_url = f"https://{gem_host}{gem_path}?key={os.environ['GEMINI_API_KEY']}"

gem_req = urllib.request.Request(
    gem_url,
    data=json.dumps({
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"responseMimeType": "application/json"}
    }).encode("utf-8"),
    headers={"Content-Type": "application/json"}
)
with urllib.request.urlopen(gem_req, timeout=45) as resp:
    gem_out = json.loads(resp.read().decode())
    data = json.loads(gem_out["candidates"][0]["content"]["parts"][0]["text"])

full_story = " ".join(s["narration"] for s in data["scenes"])
print("TITLE:", data["title"])

print("2. Generating 6 scene images...")
hf_host = "router." + "huggingface.co"
hf_path = "/hf-inference/models/black-forest-labs/FLUX.1-schnell"
hf_url = f"https://{hf_host}{hf_path}"

for idx, scene in enumerate(data["scenes"]):
    print(f"Generating image {idx+1}/6...")
    req = urllib.request.Request(
        hf_url,
        data=json.dumps({"inputs": scene["image_prompt"]}).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {os.environ['HF_TOKEN']}",
            "Content-Type": "application/json"
        }
    )
    with urllib.request.urlopen(req, timeout=60) as resp, open(f"scene_{idx}.jpg", "wb") as f:
        f.write(resp.read())

print("3. Generating voiceover and captions...")
async def make_audio():
    comm = edge_tts.Communicate(full_story, "en-US-AndrewNeural", rate="+10%", boundary="WordBoundary")
    words = []
    with open("voice.mp3", "wb") as f:
        async for chunk in comm.stream():
            if chunk["type"] == "audio":
                f.write(chunk["data"])
            elif chunk["type"] == "WordBoundary":
                start = chunk["offset"] / 10_000_000
                dur = chunk["duration"] / 10_000_000
                words.append((start, start + dur, chunk["text"].upper()))
    return words

words = asyncio.run(make_audio())

def fmt_time(t):
    h, m = int(t // 3600), int((t % 3600) // 60)
    s, ms = int(t % 60), int((t - int(t)) * 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"

with open("subs.srt", "w", encoding="utf-8") as f:
    for i in range(0, len(words), 3):
        chunk = words[i:i+3]
        text = " ".join(w[2] for w in chunk)
        f.write(f"{i//3 + 1}\n{fmt_time(chunk[0][0])} --> {fmt_time(chunk[-1][1])}\n{text}\n\n")

print("4. Rendering final video with FFmpeg...")
total_dur = words[-1][1] + 0.5
per_scene = total_dur / len(data["scenes"])
clips = []
for idx in range(len(data["scenes"])):
    out_clip = f"clip_{idx}.mp4"
    frames = int(per_scene * 30)
    subprocess.run([
        "ffmpeg", "-y", "-loop", "1", "-i", f"scene_{idx}.jpg",
        "-vf", f"scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,zoompan=z='min(zoom+0.0012,1.15)':d={frames}:x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':s=1080x1920:fps=30",
        "-t", str(per_scene), "-c:v", "libx264", "-pix_fmt", "yuv420p", out_clip
    ], check=True)
    clips.append(f"file '{out_clip}'")

with open("list.txt", "w") as f:
    f.write("\n".join(clips))

subprocess.run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", "list.txt", "-c", "copy", "raw.mp4"], check=True)
subprocess.run([
    "ffmpeg", "-y", "-i", "raw.mp4", "-i", "voice.mp3",
    "-vf", "subtitles=subs.srt:force_style='Alignment=2,MarginV=260,FontName=Impact,FontSize=24,PrimaryColour=&H00FFFFFF,OutlineColour=&H00000000,BorderStyle=1,Outline=3'",
    "-c:v", "libx264", "-preset", "fast", "-c:a", "aac", "-shortest", "final_short.mp4"
], check=True)
print("DONE! Saved final_short.mp4")
