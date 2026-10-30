# AdVance Creative correction — 2026-10-26

- Removed the generated fake branded placeholder panel from Discord poster rendering when no image is uploaded.
- Text-first ads now use the full width of the poster; no empty image tile or artwork CTA is rendered.
- When image uploads exist, the poster shows the uploaded image(s). The bot also attaches each uploaded original as a separate image attachment in the same Discord message, which users can click to open in Discord.
- Native Discord link buttons remain separate clickable buttons below the message image.

Note: This correction does not yet implement a full free-position drag-and-drop editor with saved per-element coordinates. Do not advertise arbitrary element placement as shipped until that editor and its server-side renderer persistence are added and tested.
