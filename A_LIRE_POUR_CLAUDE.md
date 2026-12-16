# Assistant écran : note pour Claude (ou toute IA de code)

On t'a envoyé ce dossier pour l'installer et l'adapter à une nouvelle personne. Lis cette note en entier avant de toucher au code.

## Ce que fait l'app
Application Windows en Python (fenêtre HTML via pywebview, ancienne fenêtre tkinter en secours), 100 % locale et gratuite (pas d'API en ligne). C'est un assistant en direct pour réunions et entretiens :
- elle capte le son du PC (WASAPI loopback, et le micro en option) et le transcrit avec faster-whisper ;
- elle capture l'écran (mss) ;
- un modèle de vision local via Ollama (`qwen3.5:9b`) écrit la réponse que l'utilisateur dit à voix haute, à la première personne.

## Matériel et logiciels
- Windows 10/11.
- Carte NVIDIA conseillée, 8 Go de VRAM minimum, idéalement 12 (développé sur une RTX 3080 Ti 12 Go, 32 Go de RAM). Sans GPU, Whisper passe sur le CPU (modèle `small`) et tout devient lent.
- Python 3.9+ avec tkinter. La fenêtre HTML utilise Edge WebView2, déjà présent dans Windows 10/11 à jour.
- Ollama (https://ollama.com/download) et le modèle conseillé par `carte.py`. Demande à l'utilisateur avant de télécharger un modèle.
- Whisper (téléchargé automatiquement au premier lancement) et le modèle Ollama sont choisis par `carte.py` selon la mémoire vidéo : 12 Go → `qwen3.5:9b` + `large-v3`, 10 Go → + `large-v3-turbo`, 8 Go → `qwen3.5:4b` + turbo, 6 Go → `qwen3.5:4b` + `small`, moins → `qwen3.5:2b`.

## Installation
1. Double-clic sur `Lancer.bat`. Au premier lancement, il crée `.venv`, installe `requirements.txt` et propose `ollama pull qwen3.5:9b`.
2. Ensuite, `Lancer.bat` démarre directement l'app (`pythonw app_web.py`).
3. Si l'installation échoue, lis le message affiché. Le fichier `.venv\installe.txt` marque une installation réussie : supprime `.venv` pour tout refaire.

## Utilisation
- Raccourcis globaux : l'app prend le premier libre de chaque liste et l'affiche sur le bouton.
  - **▶ Écouter / ■ Stop** : Ctrl+Alt+R, sinon Ctrl+Alt+Q, sinon F9.
  - **❓ Question** : F8, sinon Ctrl+Alt+E.
  - **Autre question possible** : F7, sinon Ctrl+Alt+D (passe à la suivante, puis revient à la première).
  - **Question écran** : F6, sinon Ctrl+Alt+S. La question est écrite à l'écran (chat Teams, message, document) : il la lit sur la capture actuelle et garde le son comme contexte. F8 le fait aussi tout seul quand rien de neuf n'a été dit depuis la dernière réponse.
  - **Rapide / Complet** : Ctrl+Alt+W, sinon F10.
- Trois modes de réponse :
  - **Quand j'appuie** (conseillé) : l'app écoute en continu et ne répond qu'à l'appui sur Question. Elle cherche alors la question dans les ~40 dernières secondes de son et sur 3 captures d'écran (sous-titres, documents partagés). La réponse reste affichée jusqu'à l'appui suivant.
  - **Tout seul** : l'app répond dès que l'interlocuteur a fini sa phrase.
  - **Après Stop** : enregistrement, puis une seule réponse.
- Réponse : des points rapides (**Court**) ou la réponse complète (**Détaillé**).
- Vérification (seulement après Question), affichée dans la réponse : l'IA contrôle chaque affirmation (en caché), jusqu'à 3 fois, et ne signale une faute que si la majorité en trouve une (environ 5 s). En haut de la carte : « ✓ Vérifié » ou « ✕ Erreur corrigée en vert ». Le point faux est barré et grisé ; juste en dessous, en vert, la phrase 🗣 toute prête à dire pour se rattraper. La page retrouve le point faux d'après les mots en commun avec la ligne ❌ du verdict ; sinon la correction va en tête.
- Boutons **‹ 1/3 ›** (seulement après Question) : la transcription peut être fausse, alors l'IA propose 2 autres questions qu'on a pu poser (mots qui sonnent pareil) et prépare leurs réponses en fond. On passe de l'une à l'autre et on peut revenir. Ordre en fond : liste des autres questions (~0,6 s), réponse n°2, vérification, réponse n°3.
- Langue de réponse : Français, Néerlandais, Anglais ou détection auto.

## Fichiers
| Fichier | Rôle |
|---|---|
| `app_web.py` | Fenêtre principale : toute la logique d'affichage en Python, envoie un seul état (dict JSON) à `afficher()` de la page |
| `interface/index.html` | La page (HTML/CSS/JS, rien en ligne). Ouverte directement dans un navigateur, elle montre des états de démo (`#pret`, `#faux`, `#lecture`, `#compact`) |
| `app.py` | Ancienne fenêtre tkinter, gardée en secours ; `app_web.py` y reprend les raccourcis et le découpage des réponses |
| `moteur.py` | Capture écran et son, Whisper, appels Ollama, mode direct, fiches |
| `preparer.py` | Lit tout le dossier choisi (sous-dossiers compris) et écrit les fiches, le résumé, le vocabulaire et l'entraînement dans `<dossier>/_assistant/` |
| `consigne.txt` | Prompt système commun à tous les sujets : rôle, format de réponse, règles, exemples |
| `moi.txt` | « QUI JE SUIS » : faits sur l'utilisateur, pour les questions d'entretien sur lui |
| `sujets/<nom>/` | Exemples de sujets livrés. Un sujet peut être **n'importe quel dossier**, choisi en cliquant sur le titre en haut de la fenêtre |
| `Lancer.bat`, `requirements.txt` | Installation et lancement |
| `journal.txt`, `reglages.json` | Recréés automatiquement (journal des tours, derniers réglages) |

## À adapter pour la personne (important)
Les fichiers personnels ne sont pas dans le dépôt (voir `.gitignore`) :
1. **`moi.txt`** : copie `moi.exemple.txt` en `moi.txt` et remplis-le avec ses vrais faits (formation, expériences, objectifs, forces et faiblesses). Ce qui n'y est pas, l'IA le met entre [crochets] pour que l'utilisateur complète.
2. **`consigne.txt`** : facultatif. Sans lui, l'app utilise `consigne.exemple.txt`. Pour l'adapter (profil visé, exemples), copie-le en `consigne.txt` : l'exemple 3 présente une personne fictive (Camille Martin), à remplacer par la vraie personne.
3. Modèles : `carte.py` choisit le modèle Ollama et Whisper selon la mémoire de la carte graphique (`python carte.py` pour voir le profil).
4. Pour chaque nouvelle discussion : un dossier avec tous les documents (et une note « mon rôle… » si besoin), puis titre de la fenêtre → « Choisir un dossier… ». L'app le lit toute seule, et le relit quand un fichier est ajouté, changé ou enlevé (`preparer.a_jour`).

Fichiers d'un sujet : facultatifs à la racine du dossier et écrits à la main, `sujet.txt` (règles et connaissances, dans le prompt système), `contexte.txt` (mon rôle et le but), `fiches.md` et `mots_cles.txt`. Écrits par la lecture du dossier dans `<dossier>/_assistant/`, jamais à éditer car refaits à chaque lecture : `resume.txt` (dans le prompt système), `fiches_documents.md` (fiches en 3 langues retrouvées pendant la discussion), `termes_documents.txt` et `entrainement.md`. Préparer ne touche jamais aux fichiers écrits à la main.
5. `mots_cles.txt` / `termes_documents.txt` : le vocabulaire donné à Whisper pour qu'il écrive bien les termes du sujet. Utilisé seulement en français et en anglais : sur une vraie voix flamande via Teams, il faisait inventer du texte à Whisper (« kubectl google google… »), alors qu'on comprenait autant sans.

Format d'une fiche dans `fiches.md` (le séparateur est `\n## `) :
```
## Titre de l'exercice
BRON: MIJN WERK            (ou ANDERE STUDENT / OPGAVE / THEORIE)
Mots-clés : mots en plusieurs langues pour la recherche
Code, résultats réels, faiblesses honnêtes…
```
`BRON: MIJN WERK` = le travail de l'utilisateur. `ANDERE STUDENT` = le travail de quelqu'un d'autre : l'IA ne doit jamais le présenter comme le sien (règle dans `consigne.txt`). `THEORIE` = savoir général (DevOps, REST, YANG, Ansible, Git, réseau) tiré du guide de révision.

## Contraintes techniques à respecter
- **`CONTEXTE` (num_ctx = 16384) doit être identique dans `precharger()` et `repondre()`**, sinon Ollama recharge le modèle à chaque réponse.
- **`garder_consigne()`** fait lire la consigne seule à Ollama, au chargement et à chaque ▶ Écouter. qwen3.5 est un modèle hybride : llama.cpp ne réutilise un début de prompt qu'à un point de sauvegarde. Sans ça, chaque réponse relit ~10 000 tokens (2,8 s au lieu de 1,2 s). Ne le supprime pas.
- Les fiches et le contexte vont dans le message utilisateur, jamais dans le prompt système, pour que la consigne reste en cache.
- Budget : la consigne fait ~7 500 tokens et chaque capture à 1280 px ~880 tokens. Avec 3 captures, des fiches et la réponse, on approche des 16 384. Si tu allonges beaucoup la consigne ou le sujet.txt, mesure `prompt_eval_count`.
- La vérification tourne sans « think », avec un vote à 3 : sur 18 réponses piégées, 9/9 fautes trouvées avec la bonne phrase et 2/9 fausses alertes, en ~6 s. Avec « think » : 47 s en moyenne et 7 sorties vides sur 18 (le modèle épuise sa limite de texte en réfléchissant).
- Les fichiers `consigne.txt`, `moi.txt` et ceux du sujet sont relus à chaque réponse : on peut les modifier sans relancer l'app. Après une modification de code, il faut relancer.
- Ne modifie pas la consigne pendant que l'utilisateur fait un test en direct : propose plutôt.

## Vérifier que ça marche
- `.venv\Scripts\python.exe -c "import moteur, app"` : les `assert` en bas des deux fichiers sont des auto-tests.
- Ensuite, un test réel : mode « Quand j'appuie », une vidéo d'entretien YouTube avec sous-titres, puis F8. La réponse doit commencer en ~2 s et la vérification arriver quelques secondes plus tard.
- `journal.txt` montre chaque tour : ce qui a été entendu, la réponse et les temps.
