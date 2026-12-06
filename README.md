# programar-redes-meta

Skill para agentes de código (Claude Code, Codex, Cursor...) que programa publicaciones orgánicas en **Facebook e Instagram** con la Graph API de Meta, sin servicios de pago ni Meta Business Suite.

- Imagen, carrusel y reel.
- Facebook queda programado de forma nativa.
- Instagram, que no se puede programar por API, se publica desde una cola con cron. Si falla, reintenta una vez y avisa por correo, Telegram, ntfy o lo que configures.
- Un solo script en Python con la biblioteca estándar, sin dependencias.

## Instalar

```bash
npx skills add raymondragonn/programar-redes-meta
```

O copia `skills/programar-redes-meta/` a `~/.claude/skills/`.

La configuración (token, IDs, cron) está en [SKILL.md](skills/programar-redes-meta/SKILL.md#puesta-en-marcha-una-sola-vez).

## Licencia

MIT
