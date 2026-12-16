"""绘制原生小窗的离屏验收帧，并用 Qt 整理本次面板和小窗截图。"""
import ctypes
import os
from pathlib import Path
import sys
from unittest.mock import Mock
from uuid import UUID

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6.QtCore import Qt, QRect
from PySide6.QtGui import QColor, QFont, QFontDatabase, QGuiApplication, QImage, QPainter, QRawFont

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
import 任务栏小窗 as widget


def envelopes(folder):
    token = ctypes.c_size_t()
    startup = widget.GdiplusStartupInput(1, None, False, False)
    assert widget.gdip.GdiplusStartup(ctypes.byref(token), ctypes.byref(startup), None) == 0
    encoder = ctypes.create_string_buffer(UUID('557cf406-1a04-11d3-9a73-0000f81ef32e').bytes_le)
    bar = widget.Bar(offscreen=True)
    now = 1_780_000_000
    titles = {'zh': ('复核玩具区试装载荷和轮轴角度', '整理车头与内侧卡扣的复测记录'),
              'en': ('Review the toy car and axle assembly', 'Review the toy car assembly checklist'),
              'ko': ('장난감 자동차와 차축 조립 검토', '장난감 자동차 조립 확인 기록')}
    for lang in ('zh','en','ko'):
        widget.set_lang(lang)
        records = {}
        for i,state in enumerate(('done','done','done','done','done','error','interrupted')):
            jid = 'fixture-' + str(i)
            records[jid] = dict(id=jid, state=state, kind='ask', engines=['claude'], title=titles[lang][i % 2],
                                result_version='v'+str(i), u=1, finished=f'2026-05-29 12:00:{59-i:02d}')
        states = dict.fromkeys(widget.ENGINES,'idle')
        bar.info = dict(agents=widget.ENGINES,S=states,running=[],outcomes=records,quota={},wins={},today=7,read_at=now)
        for theme, name in [('light','白瓷'),('dark','夜航')]:
            for scale in (1.5,2.):
                bar.reset_motion(); bar.drop_card_cache()
                bar.unread = tuple(dict(id=jid, to_user=True, alert=r['state']!='done') for jid,r in records.items())
                bar.toast, bar.results, bar.done_until, bar.refreshed_at = None, [], 0., 0.
                bar.theme_name, bar.mode, bar.press, bar.autohide = theme, 'always', None, False
                bar.choice_jobs, bar.choice_page, bar.L = (), 0, {}
                bar.bind_targets(bar.L, now); bar.act(bar.pointer_action('envelope')); bar.card = 1.
                assert [j['state'] for j in bar.choice_jobs[:3]] == ['error','interrupted','done']
                slot=dict(work=(0,0,2880,1700),left=1340,right=2620,top=1700,h=round(48*scale),scale=scale)
                layout = bar.layout(slot,now,states,with_card=True)
                x,y,w,h = layout['win']; bar.ensure_surface(w,h)
                colors=widget.THEMES[theme]
                widget.gdip.GdipGraphicsClear(bar.gfx,widget.argb('#EEECE8' if colors['light'] else '#24272C'))
                bar.draw_layers(layout,states,colors,now,x,y)
                bar.L=layout
                actions=[act[1] for _,act in layout['hits'] if act[0]=='open']
                assert actions[:3] == ['#job=fixture-5','#job=fixture-6','#job=fixture-0'], actions
                # Hold the painted row while a newer result arrives, then dispatch its native hit action.
                hit=next(i for i,(_,act) in enumerate(layout['hits']) if act==('open','#job=fixture-6'))
                bar.open_panel=Mock()
                chosen=bar.pointer_action(f'card:{hit}')
                bar.info['outcomes']['arrival']=dict(records['fixture-0'],id='arrival')
                bar.bind_targets(layout,now+1); bar.act(chosen)
                bar.open_panel.assert_called_once_with('#job=fixture-6',clicked=True)
                del bar.info['outcomes']['arrival']
                out=folder/f'{name}-信封-{lang}-{int(scale*100)}.png'
                assert widget.gdip.GdipSaveImageToFile(bar.bmp,str(out),encoder,None)==0
    print('PASS 12 native envelope frames and 12 painted-row targets')


def sheet(folder):
    groups=[['白瓷-话题入口-en','夜航-话题入口-ko','手机360-话题入口-zh']]
    for name in ('白瓷','夜航'):
        groups.append([f'{name}-{stage}' for stage in ('当前改动-选行','质询草稿','改动已更新')])
    groups.append(['手机360-品牌-en','手机360-品牌-ko'])
    for name in ('白瓷','夜航'):
        for scale in (150,200):
            groups.append([f'{name}-信封-{lang}-{scale}' for lang in ('zh','en','ko')])
    groups=[[folder/(stem+'.png') for stem in stems] for stems in groups]
    paths={p for group in groups for p in group}
    assert paths == {p for p in folder.glob('*.png') if p.name!='联系表.png'}
    font_path=Path(os.environ['WINDIR'])/'Fonts'/'msyh.ttc'
    font_id=QFontDatabase.addApplicationFont(str(font_path))
    font=QFont(QFontDatabase.applicationFontFamilies(font_id)[0],11)
    assert QRawFont.fromFont(font).supportsCharacter(ord('白'))
    cell_w, cell_h, columns=430,300,3
    count=sum((len(g)+columns-1)//columns for g in groups)
    out=QImage(cell_w*columns,cell_h*count,QImage.Format_RGB32);out.fill(QColor('#e8e7e3'))
    painter=QPainter(out);painter.setFont(font);painter.setPen(QColor('#292b30'))
    row_base=0
    for group in groups:
        for i,p in enumerate(group):
            x=i%columns*cell_w;y=(row_base+i//columns)*cell_h
            img=QImage(str(p));assert not img.isNull(),p
            img=img.scaled(cell_w-18,cell_h-40,Qt.KeepAspectRatio,Qt.SmoothTransformation)
            painter.drawImage(x+(cell_w-img.width())//2,y+8,img)
            parts=p.stem.split('-')
            words={'en':'英文','ko':'韩文','zh':'中文','150':'150%','200':'200%'}
            caption=' · '.join(words.get(part,part) for part in parts)
            painter.drawText(QRect(x+4,y+cell_h-30,cell_w-8,24),Qt.AlignCenter,caption)
        row_base+=(len(group)+columns-1)//columns
    painter.end();assert out.save(str(folder/'联系表.png'))
    print(f'PASS contact sheet: {len(paths)} images')


if __name__ == '__main__':
    app=QGuiApplication([])
    folder=ROOT/'workspace'/'截图'/'v4.9'/'F1'
    folder.mkdir(parents=True,exist_ok=True)
    if '--sheet' in sys.argv: sheet(folder)
    else: envelopes(folder)
