"""Encode the rendered Qt frames in chronological order."""
from pathlib import Path
import sys

import av
from PIL import Image


frames = sorted(Path(sys.argv[1]).glob('*.jpg'))
with av.open(sys.argv[2], 'w', options={'movflags': '+faststart'}) as movie:
    video = movie.add_stream('libx264', rate=int(sys.argv[3]))
    with Image.open(frames[0]) as sample:
        video.width, video.height = sample.size
    video.pix_fmt = 'yuv420p'
    video.options = {'crf': '18', 'preset': 'veryfast', 'threads': '2'}
    for path in frames:
        with Image.open(path) as image:
            for packet in video.encode(av.VideoFrame.from_image(image)):
                movie.mux(packet)
    for packet in video.encode():
        movie.mux(packet)
with av.open(sys.argv[2]) as movie:
    assert sum(1 for _ in movie.decode(video=0)) == len(frames)
