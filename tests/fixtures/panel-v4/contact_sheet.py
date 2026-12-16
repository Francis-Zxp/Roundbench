from pathlib import Path
import sys

from PIL import Image, ImageDraw, ImageFont


def main(folder):
    modes = ('白瓷', '夜航', '手机-360')
    views = ('总览', '统计', '话题', '话题排队', '再问一次', '记录详情', '展开记录', '辩论',
             '交接卡', '设置', '流向', '星图', '时间线', '工作室排队', '工作室结论')
    widths = (600, 600, 180)
    margin, gap, heading, height = 18, 14, 50, 375
    native = [('小窗卡片', 'card'), ('小窗排队', 'queued')]
    sheet = Image.new('RGB', (sum(widths) + gap * 2 + margin * 2,
                              heading + (len(views) + len(native)) * (height + 40) + margin), '#f3f3f2')
    draw = ImageDraw.Draw(sheet)
    font = ImageFont.truetype('msyh.ttc', 20)
    for col, mode in enumerate(modes):
        x = margin + sum(widths[:col]) + gap * col
        draw.text((x, 10), mode, font=font, fill='#23282a')
        for row, view in enumerate(views):
            y = heading + row * (height + 40)
            if col == 0:
                draw.text((x, y), view, font=font, fill='#384149')
            with Image.open(folder / f'{mode}-{view}.png') as shot:
                size = (360, 800) if col == 2 else (1440, 900)
                assert shot.size == size, (mode, view, shot.size)
                shot.thumbnail((widths[col], height), Image.Resampling.LANCZOS)
                sheet.paste(shot, (x, y + 30))
    for i, (name, state) in enumerate(native):
        y = heading + (len(views) + i) * (height + 40)
        draw.text((margin, y), name, font=font, fill='#384149')
        draw.text((margin + sum(widths[:2]) + 2 * gap, y), '底盘右侧', font=font, fill='#384149')
        for col, (edge, theme) in enumerate([('taskbar','light'), ('taskbar','dark'), ('right','light')]):
            with Image.open(folder / f'state-{state}-{edge}-{theme}.png') as shot:
                shot.thumbnail((widths[col], height), Image.Resampling.LANCZOS)
                sheet.paste(shot, (margin + sum(widths[:col]) + col * gap, y + 30))
    sheet.save(folder / '联系表.png')


if __name__ == '__main__':
    main(Path(sys.argv[1]))
