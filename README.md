# reels

Pipeline automático dos Reels de @bryandbernhardt.dev (programação e agentes de IA).

- `engine/render_reel.py roteiro.json saida.mp4` gera um Reels 1080x1920 a 30 fps.
- `engine/stills.py roteiro.json sheet.png` gera uma prévia com uma tela por cena.
- `roteiros/` guarda os roteiros (JSON), `videos/` os MP4 publicados.
- `historico.md` registra cada post para não repetir temas.

Os vídeos são servidos via jsDelivr:
`https://cdn.jsdelivr.net/gh/bryandbernhardt/reels@<commit>/videos/<arquivo>.mp4`
