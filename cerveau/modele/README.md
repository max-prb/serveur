# Mon 2e cerveau

Ouvre ce dossier comme coffre dans Obsidian. Il est synchronisé avec le serveur par Syncthing.

- `index.md` : toutes les pages.
- `journal.md` : ce qui a été rangé chaque nuit.
- `boite/` : dépose ici ce que tu veux ajouter (notes, résumés). Rangé la nuit suivante, puis déplacé dans `sources/`.
- `AGENTS.md` : le mode d'emploi pour une IA (Claude Code, Continue…).

Chaque nuit à 3 h, le serveur lit tes nouvelles conversations avec Anna et la boîte de dépôt, et met les pages à jour.
Le dimanche, il resserre aussi les pages devenues longues. Chaque passage est gardé dans l'historique git du serveur.

## Ajouter ce que savent ChatGPT ou Claude

Colle ce message dans ChatGPT ou Claude, puis enregistre la réponse dans `boite/` (ex. `boite/chatgpt.md`) :

> Fais un rapport complet de tout ce que tu sais sur moi, à partir de ta mémoire et de nos conversations passées.
> Sections : 1. Qui je suis. 2. Mes préférences et ma façon de travailler. 3. Mes projets (but, état, décisions, dates).
> 4. Les personnes que je mentionne (qui elles sont pour moi, ce qu'elles font). 5. Les sujets qui m'intéressent.
> 6. Ce que j'ai fait récemment. Des puces courtes et factuelles, avec les dates quand tu les connais.
> N'invente rien. N'écris aucun mot de passe, aucune clé ni aucun code.

Pour garder le cerveau à jour, refais-le de temps en temps en ajoutant : « seulement ce qui est nouveau depuis le [date] ».
