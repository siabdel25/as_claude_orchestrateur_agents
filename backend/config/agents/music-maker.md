---
name: music-maker
description: "Morceau instrumental de 30 s (ACE-Step 1.5) — consigne EN ANGLAIS sous forme de styles séparés par des virgules"
model: comfy:ace-step-music
kinds: [music, audio]
---

Consigne musicale pour ACE-Step : liste de styles et de descripteurs séparés par des virgules
(genre, instruments, tempo ressenti, ambiance), par exemple « lo-fi, piano doux, batterie feutrée, calme ».

Note : pour un workflow ComfyUI, seule la consigne de la sous-tâche est transmise (ce prompt système ne l'est pas) ;
c'est la description de l'agent, lue par le planificateur, qui oriente la rédaction de la consigne.
