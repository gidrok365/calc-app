# Рендери поста охорони (three.js у headless Chromium)

- `post.html?L=3&W=2&e=siding|prof&v=fr|fl` — сцена поста (текстури з `tex/`, `three.min.js` з кореня).
- `shoot.js` — Playwright: з кореня репо `python3 -m http.server 8765`, потім `node tools/render/shoot.js tools/render`.
- `post_kp.py` — разовий PDF-КП поста (ціни в ньому — ручна оцінка, не з прайсу `bot/pricing.py`).
- `*.jpg` — поточні рендери. Це чернетка: 3D-вигляд, не фото.
