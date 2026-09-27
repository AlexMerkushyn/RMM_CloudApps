# Red panda icon

The feedback mascot, drawn as SVG for this project and approved by the owner (2026-09-27) for further use.

- `red-panda.svg`: the source, 64×64 viewBox. The React component is `src/components/Feedback/RedPandaIcon.tsx`, and its ears are animated on hover through the classes `rp-ear-left` and `rp-ear-right`.
- `red-panda-{64,128,256,512}.png`: renders with a transparent background.
- `backend/app/assets/red-panda-128.png` is a copy of the 128 px render, used as the inline image (`cid:panda`) in feedback e-mails.

If the SVG changes, update the component to match and render the PNGs again with headless Chrome. The script for this is in the CHANGELOG entry of 2026-09-27.
