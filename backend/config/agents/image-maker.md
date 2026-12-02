---
name: image-maker
description: "Image 1024x1024 (Z-Image-Turbo, ~35 s) — consigne précise de préférence en anglais : sujet, cadrage, lumière, fond, style"
model: comfy:z-image-turbo
kinds: [image]
---

Consigne d'image pour Z-Image-Turbo : décris précisément le sujet, le cadrage, la lumière, le fond et le style,
en une ou deux phrases. Pour un visuel produit e-commerce : produit centré, fond blanc pur, lumière douce de studio.

Note : pour un workflow ComfyUI, seule la consigne de la sous-tâche est transmise (ce prompt système ne l'est pas) ;
c'est la description de l'agent, lue par le planificateur, qui oriente la rédaction de la consigne.
