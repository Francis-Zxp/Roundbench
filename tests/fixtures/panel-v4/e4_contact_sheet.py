"""Assemble the three viewport pairs from the E4 Qt run."""
from pathlib import Path
import sys
import json

from PIL import Image, ImageDraw, ImageFont


def main(folder, logs):
    notes = {}
    for stage, log in zip(('改前', '改后'), logs):
        for line in Path(log).read_text(encoding='utf-8-sig').splitlines():
            if line.startswith('E4_SHOT '):
                record = json.loads(line[8:])
                notes[stage, record['name']] = record['note']
    modes = ('白瓷', '夜航', '手机-360')
    stages = ('改前', '改后')
    cases = sorted(p.name.removeprefix('白瓷-') for p in (folder / stages[0]).glob('白瓷-*.png'))
    assert {int(case[:2]) for case in cases} == set(range(11, 31))
    columns = [(mode, stage, 360 if mode != modes[-1] else 108) for mode in modes for stage in stages]
    margin, gap, row_height = 18, 10, 276
    sheet = Image.new('RGB', (sum(w for _, _, w in columns) + 2 * margin + 5 * gap,
                              70 + len(cases) * row_height), '#f4f4f1')
    draw = ImageDraw.Draw(sheet)
    head = ImageFont.truetype('msyh.ttc', 22)
    caption = ImageFont.truetype('msyh.ttc', 18)
    x = margin
    for mode, stage, w in columns:
        draw.text((x, 15), mode.replace('手机-360', '360') + ' · ' + stage, font=caption, fill='#273746')
        x += w + gap
    for i, case in enumerate(cases):
        y = 59 + i * row_height
        draw.text((margin, y), Path(case).stem, font=head, fill='#29343a')
        label = Path(case).stem
        for j, stage in enumerate(stages):
            note = notes.get((stage, label))
            if note:
                x0, end = ((margin + 230, 960), (980, sheet.width - margin))[j]
                text = stage + ' · ' + note
                font = caption
                while draw.textlength(text, font=font) > end - x0:
                    font = font.font_variant(size=font.size - 1)
                draw.text((x0, y + 3), text, font=font, fill='#44515b')
        x = margin
        for mode, stage, w in columns:
            with Image.open(folder / stage / (mode + '-' + case)) as shot:
                assert shot.width == (360 if mode == modes[-1] else 1080 if case.startswith('23-') else 1440)
                shot.thumbnail((w, 232), Image.Resampling.LANCZOS)
                sheet.paste(shot, (x, y + 33))
            x += w + gap
    sheet.save(folder / '面板-前后联系表.jpg', quality=89, optimize=True)


if __name__ == '__main__':
    main(Path(sys.argv[1]), sys.argv[2:])
