# 400K Priv — Web Edition

Frontend estático e backend de downloader separado. O visitante não instala programas.

## Fazer o downloader funcionar

O botão de verificar link só funciona depois que o backend for publicado. A pasta `backend/` contém a API FastAPI que executa yt-dlp e FFmpeg no servidor. Siga `backend/README.md` para publicar no Render e depois informe a URL pública em **Configurações → API do downloader**.

### Arquitetura
- Frontend: Cloudflare Pages ou hospedagem estática equivalente.
- Backend: Docker service em Render (configuração de teste em `backend/render.yaml`).
- yt-dlp, FFmpeg e Node.js: instalados dentro do contêiner do servidor, nunca no PC do visitante.

### Recursos que já existem no frontend
- Consulta de metadados, seletor de qualidade/formato, fila, progresso e download do arquivo final (dependem do backend publicado).
- Conversor de imagens e extrator de miniaturas locais no navegador.
- As demais ferramentas são telas preparadas e ainda não devem ser consideradas concluídas.
