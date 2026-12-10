# 400K Priv Downloader API

API online com FastAPI + yt-dlp + FFmpeg. O yt-dlp e o FFmpeg rodam no servidor, não no computador do visitante.

## Publicar no Render

1. Envie a pasta `400KPriv-Web` para um repositório GitHub.
2. No Render, escolha **New → Blueprint** e conecte esse repositório. O arquivo `backend/render.yaml` cria o serviço. Se preferir criar Web Service manualmente, escolha Docker e use `backend/Dockerfile` como Dockerfile.
3. Aguarde o deploy. O Dockerfile instala Python, FFmpeg e Node.js 22 (runtime JS usado pelo yt-dlp em extrações compatíveis).
4. Abra `https://SEU-SERVICO.onrender.com/api/health`. A resposta deve conter `ok: true`, `ffmpeg_available: true` e `node_available: true`.
5. Copie a URL base `https://SEU-SERVICO.onrender.com` para **Configurações → API do downloader** no site e clique em **Testar conexão**.

O CORS está liberado para o primeiro teste público (`ALLOWED_ORIGINS=*`). Depois de publicar, é melhor restringir essa variável ao domínio exato do site.

## Teste

- `GET /api/health` verifica o serviço e os executáveis.
- `POST /api/info` recebe `{"url":"https://..."}` e retorna metadados.
- `POST /api/download` recebe `url`, `quality` (`best`, `1080`, `720`, `480`, `360`) e `format` (`video_mp4`, `video_original`, `audio_mp3`).

## Limitações

- A compatibilidade varia por plataforma e pode mudar quando os sites alteram seus sistemas.
- Não acessa conteúdo privado, protegido por DRM ou paywall; use somente conteúdo que você tem autorização para baixar.
- O plano gratuito do Render pode suspender o serviço por inatividade, tem recursos limitados e armazenamento temporário. Arquivos e fila podem desaparecer após reinicializações; não é hospedagem de produção para downloads grandes ou longos.
- Esta API é pública e sem autenticação nesta versão de teste. Não publique para uso amplo sem adicionar limites de tráfego, proteção contra abuso e armazenamento adequado.
