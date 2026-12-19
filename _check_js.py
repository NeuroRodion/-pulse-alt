import re, subprocess, tempfile, os, sys
html = open('index.html', encoding='utf-8').read()
m = re.search(r'<script>(.*?)</script>', html, re.S)
js = m.group(1)
p = os.path.join(tempfile.gettempdir(), '_pulse_check.js')
open(p, 'w', encoding='utf-8').write(js)
r = subprocess.run(['node', '--check', p], capture_output=True, text=True)
print("node --check:", "OK" if r.returncode == 0 else "FAIL")
if r.returncode != 0:
    print(r.stderr[:2000])