from PIL import Image,ImageDraw,ImageFont
import subprocess
fp=subprocess.run("fc-list :lang=ja file | head -1 | cut -d: -f1",shell=True,capture_output=True,text=True).stdout.strip()
s=Image.new('RGB',(1280,375*7),'white');d=ImageDraw.Draw(s);f=ImageFont.truetype(fp,24)
for i,c in enumerate('ABCDEFG'):
    for j in(1,2):
        d.text(((j-1)*640+12,i*375+4),f'{i+1}　画像{j}',fill='black',font=f)
        s.paste(Image.open(f'{c}{j}.png').convert('RGB').resize((640,335)),((j-1)*640,i*375+40))
s.save('/home/claude/og_1227/images-1227b.png')
