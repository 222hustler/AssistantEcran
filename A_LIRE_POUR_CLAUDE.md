# Assistant écran : notes techniques (pour Claude ou toute IA de code)

Lis cette note en entier avant de toucher au code. Le fonctionnement côté utilisateur est dans `README.md`.

## Ce que fait l'app
Application Windows en Python, 100 % locale et gratuite, sans API en ligne. C'est un assistant en direct pour réunions et entretiens :
- elle capte le son du PC (WASAPI loopback, avec PyAudioWPatch) et le micro en option, puis transcrit avec faster-whisper ;
- elle capture l'écran avec mss, en grisant sa propre fenêtre (`moteur.masque`) ;
- un modèle local de vision, via Ollama, écrit la réponse que l'utilisateur dit à voix haute, à la première personne.

La fenêtre est une page HTML affichée par pywebview (Edge WebView2). L'ancienne fenêtre tkinter (`app.py`) reste en secours.

## Architecture
- `app_web.py` (classe `Fenetre`) : toute la logique de l'interface. Une seule boucle, dans le thread lancé par `webview.start`, traite une file d'événements toutes les 40 ms. Ces événements viennent du moteur, des raccourcis, de la page et de la lecture du dossier. Ensuite `_etat_page()` construit un dict, envoyé à la page avec `run_js("afficher(...)")`, seulement s'il a changé.
- `interface/index.html` : `afficher(e)` dessine tout à partir de ce dict. Les clics appellent `pywebview.api.agir(nom, arg)` (classe `Api`), qui met `("ui", (nom, arg))` dans la file. La page ne garde aucun état métier, sauf l'ouverture des réglages et du menu.
  - `mettreEnForme(texte, verif)` transforme la réponse en HTML (puces, blocs de code avec Copier, ⚠).
  - Pendant la vérification, `fautes()` lit les lignes ❌ / 🗣 du verdict, et `pointFautif()` retrouve la puce fausse grâce aux mots en commun. Cette puce est barrée, et la correction s'affiche en vert juste en dessous. Si aucune puce ne correspond, la correction va en tête.
  - Hors de pywebview, par exemple quand on ouvre le fichier dans un navigateur, la page montre des démos : `DEMO.pret`, `faux`, `ok`, `lecture`, `compact`, `install`.
- `moteur.py` (classe `Moteur`) : capture, Whisper, appels à Ollama, recherche des fiches, vérification. Il émet des événements : `statut`, `modeles`, `pret`, `nouvelle`, `morceau`, `fin_tour`, `autres`, `autre_morceau`, `autre_fin`, `nouvelle2`, `fin2`, `coupe`, `fini`, `fini_direct`, `erreur`, `entendu`, `alerte`, `capture_finie`, `transcription`, `doc_morceau`, `doc_fin`.
  - Toutes les demandes à Ollama passent par `_flux()`.
  - `Moteur._seul()` lance un travail hors écoute, annulable comme une session : `demander()` (question tapée au repos, avec une capture de l'écran) et `compte_rendu()`.
  - Une `Session` avec `entrainement=(question, réponse attendue)` enregistre le micro, puis `evaluer()` note la réponse dite (piste « Moi » seulement).
  - Pendant l'écoute, `question(s, tapee=…)` ajoute `TAPEE` à la place de `DEMANDE` : pas d'autres questions possibles, puisque rien n'a pu être mal entendu.
- `app_web.py` affiche un `doc` (entraînement noté, compte rendu) à la place de la réponse : `{titre, texte, aide, note, actions}`. Les actions sont des liens de la page (`exercice`, `fermer`, `ouvrir_fichier`). `noter()` retire la ligne `NOTE: x/10` et la note va dans `<dossier>/_assistant/notes.json`.
- `preparer.py` : lit le dossier choisi et écrit dans `<dossier>/_assistant/`. Le fichier `_assistant/sources.json` garde l'empreinte des documents (date et taille), et `a_jour()` s'en sert pour savoir s'il faut relire.
- `carte.py` : `profil()` donne (modèle Ollama, Whisper, description) selon la mémoire vidéo lue par `nvidia-smi`. `moteur.MODELE_CONSEILLE` et `moteur.WHISPER_GPU` en viennent.
- `installation.py` : l'écran du premier lancement. `il_manque()` regarde s'il manque Ollama, un modèle de vision ou Whisper. `elements()` construit la liste à cocher, et `installer()` fait le travail : winget pour Ollama, `/api/pull` en flux pour les modèles, `download_model` pour Whisper, dont la progression est mesurée en regardant grossir le cache. `ollama_exe()` trouve Ollama même juste après son installation, quand le PATH de l'app n'est pas encore à jour.
- `app.py` : l'ancienne fenêtre tkinter. `app_web.py` lui reprend les raccourcis, `decouper()` et les constantes.

## Matériel et modèles
- Windows 10/11, Python 3.9+ avec tkinter, Ollama.
- `carte.py` choisit selon la mémoire vidéo :

  | Mémoire vidéo | Modèle | Whisper |
  |---|---|---|
  | 12 Go | `qwen3.5:9b` | `large-v3` |
  | 10 Go | `qwen3.5:9b` | `large-v3-turbo` |
  | 8 Go | `qwen3.5:4b` | `large-v3-turbo` |
  | 6 Go | `qwen3.5:4b` | `small` |
  | moins | `qwen3.5:2b` | `small` |

  Le profil 12 Go a été mesuré sur une RTX 3080 Ti. Les autres sont estimés d'après la taille des modèles.
- Whisper tourne d'abord sur la carte (`int8_float16`), sinon `small` sur le processeur. Les DLL CUDA sont prises dans le dossier d'Ollama.
- Demande toujours à l'utilisateur avant de télécharger un modèle, et vérifie que le tag existe sur ollama.com.

## Installation
1. `Lancer.bat` crée `.venv`, installe `requirements.txt` et vérifie les imports. Il écrit `.venv\installe.txt` quand tout a réussi : supprime `.venv` pour tout refaire.
2. Ensuite il lance `pythonw app_web.py`. Sans pywebview, celui-ci retombe sur `app.py`.
3. Au démarrage, `Fenetre._verifier_installation()` affiche l'écran d'installation s'il manque quelque chose, sinon charge le modèle. Cet écran s'ouvre aussi depuis Réglages → Installer d'autres modèles.

## Utilisation (rappel)
- Raccourcis globaux (`RegisterHotKey`) : pour chaque action, le premier libre de la liste.
  - Écouter/Stop : Ctrl+Alt+R, Ctrl+Alt+Q, F9.
  - Question : F8, Ctrl+Alt+E.
  - Écran : F6, Ctrl+Alt+S.
  - Autre question : F7, Ctrl+Alt+D.
  - Court/Détaillé : Ctrl+Alt+W, F10.
- Modes : **Sur demande** (`appui`), **Tout seul** (`auto`) et **Après Stop** (`arret`). Pendant l'enregistrement, Après Stop réduit la fenêtre à une barre.
- La vérification (`VOTES = 3`, à la majorité) et les autres questions possibles (`N_AUTRES = 2`) ne tournent qu'après un appui sur Question (ou une question tapée). Il n'y a pas d'autres questions pour une question lue à l'écran ou tapée.
- `moteur.TYPES` : une ligne par type de discussion, ajoutée en fin de message (jamais dans le système, pour garder le cache). `moteur.type_discussion` est réglé par la fenêtre, comme `moteur.sujet`. Le type Entretien demande la méthode STAR et interdit d'inventer l'anecdote : ce qui n'est pas dans `moi.txt` va entre [crochets].
- Le compte rendu a son propre prompt système court (pas la consigne) et coupe la transcription à `TRANSCRIPTION_MAX` caractères pour tenir dans `CONTEXTE`.
- Pour trouver la question, la Question regarde `FENETRE = 40` secondes de son et `IMAGES_MAX = 3` captures.

## Fichiers personnels (jamais dans le dépôt, voir `.gitignore`)
1. **`moi.txt`** : copie `moi.exemple.txt` et remplis-le avec les vrais faits de la personne. Ce qui n'y est pas, l'IA le met entre [crochets]. S'il manque, l'app marche quand même, avec des crochets partout.
2. **`consigne.txt`** : facultatif. `moteur.CONSIGNE` prend `consigne.txt` s'il existe, sinon `consigne.exemple.txt`. L'exemple 3 présente une personne fictive (Camille Martin) : à remplacer par la vraie personne dans sa copie.
3. `reglages.json` et `journal.txt` sont recréés tout seuls. Le journal contient la transcription et les réponses de la dernière session.

## Un sujet = un dossier
- `moteur.sujet` contient le chemin absolu du dossier, ou None pour « Aucun sujet ». Un nom seul (par exemple `"Projet Dupont"`) est cherché dans `sujets/`, et les bancs de test s'en servent.
- Fichiers facultatifs à la racine, écrits à la main (`A_LA_MAIN`) :
  - `sujet.txt` : règles et connaissances, ajoutées au prompt système ;
  - `contexte.txt` : mon rôle et le but ;
  - `fiches.md` : des fiches ;
  - `mots_cles.txt` : le vocabulaire.
- Tout le reste du dossier, sous-dossiers compris, compte comme documents : `.pdf .docx .txt .md .csv .png .jpg`, 300 au plus. Les dossiers cachés et `_assistant` sont ignorés.
- La lecture écrit dans `_assistant/` (à ne jamais éditer, tout est refait à chaque lecture) :
  - `resume.txt`, avec le rôle déduit des documents, ajouté au prompt système ;
  - `fiches_documents.md` : les fiches, avec mots-clés et questions en FR/NL/EN ;
  - `termes_documents.txt` ;
  - `entrainement.md` : 15 questions avec leurs réponses ;
  - `sources.json`.
- La recherche des fiches (`fiches_pour`) se fait par mots-clés, avec une pondération idf ; les titres et les lignes de mots-clés comptent double. Le seuil est `min(4.5, 1.5 * log(nombre de fiches))`, pour que les petits dossiers marchent aussi.
- Le vocabulaire (`mots_cles.txt` + `termes_documents.txt`) est donné à Whisper comme hotwords, coupé à 650 caractères, **seulement en français et en anglais**. Sur une vraie voix flamande via Teams, il faisait inventer du texte à Whisper.

Format d'une fiche dans `fiches.md` (le séparateur est `\n## `) :
```
## Titre
BRON: MIJN WERK            (facultatif : ou ANDERE STUDENT / OPGAVE / THEORIE)
Mots-clés : mots en plusieurs langues pour la recherche
Faits, chiffres, code, résultats…
```
`BRON: ANDERE STUDENT` marque le travail de quelqu'un d'autre. La consigne interdit à l'IA de le présenter comme celui de l'utilisateur.

## Contraintes techniques à respecter
- **`CONTEXTE` (num_ctx = 16384) doit être le même partout** : dans `precharger()`, `garder_consigne()`, `repondre()` et la vérification. Sinon Ollama recharge le modèle à chaque réponse.
- **`garder_consigne()`** fait lire la consigne seule à Ollama, au chargement et à chaque Écouter. qwen3.5 est un modèle hybride : llama.cpp ne réutilise un début de prompt qu'à un point de sauvegarde. Sans cette étape, chaque réponse relit ~10 000 tokens (2,8 s au lieu de 1,2 s). Ne la supprime pas.
- Les fiches et le contexte vont dans le message utilisateur, jamais dans le prompt système, pour que la consigne reste en cache.
- Budget : la consigne fait ~7 500 tokens, et chaque capture à 1280 px ~880 tokens. Avec 3 captures, des fiches et la réponse, on approche des 16 384. Si tu allonges beaucoup la consigne ou `sujet.txt`, mesure `prompt_eval_count`.
- La vérification tourne sans « think », avec un vote à 3. Sur 18 réponses piégées, elle a trouvé 9 fautes sur 9 avec la bonne phrase, pour 2 fausses alertes sur 9, en ~6 s. Avec « think » : 47 s en moyenne, et 7 sorties vides sur 18.
- La consigne, `moi.txt` et les fichiers du sujet sont relus à chaque réponse : on peut les modifier sans relancer. Après une modification de code, il faut relancer.
- Ne modifie pas la consigne pendant que l'utilisateur fait un test en direct : propose plutôt.

## Vérifier que ça marche
- Les `assert` en bas des fichiers servent d'auto-tests :
  ```
  .venv\Scripts\python.exe -c "import moteur, app, app_web, carte, installation"
  ```
- Ouvre `interface/index.html` dans un navigateur et lance `afficher(DEMO.faux)` (ou `install`, `lecture`…) dans la console pour voir chaque état.
- Test réel : mode Sur demande, une vidéo d'entretien avec sous-titres, puis F8. La réponse doit commencer en ~2 s, et la vérification arriver quelques secondes plus tard.
- `journal.txt` montre chaque tour : ce qui a été entendu, la réponse et les temps.
- Mesuré sur RTX 3080 Ti avec `qwen3.5:9b` : une note d'entraînement en ~1,5 s, un compte rendu en ~2 s, une question tapée en ~1,7 s.
