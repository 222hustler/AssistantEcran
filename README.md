# Assistant écran

Un assistant en direct pour Windows, **100 % local et gratuit** : il écoute la réunion (le son du PC et, si tu veux, ton micro), regarde ton écran, et affiche en quelques secondes la réponse à la question qu'on vient de te poser, à la première personne, prête à être dite.

Tu peux lui donner un dossier avec tous les documents d'un projet (PDF, Word, notes, plans). Il le lit avant la réunion, prépare des fiches et des questions d'entraînement, puis s'en sert pour répondre.

Rien ne part sur Internet : la transcription (Whisper) et l'IA (Ollama) tournent sur ta carte graphique.

<p align="center">
  <img src="docs/repos.png" width="330" alt="Au repos : les questions d'entraînement du dossier">
  <img src="docs/reponse.png" width="330" alt="Une réponse, avec un point faux barré et sa correction en vert">
</p>

> Utilise-le là où c'est permis. Préviens les personnes enregistrées quand la loi ou les règles de la réunion l'exigent, et respecte le règlement des examens.

## Comment ça marche

```
son du PC + micro ──► Whisper (transcription locale) ──┐
captures d'écran ─────────────────────────────────────►├─► modèle Ollama (lit le texte ET l'image) ──► réponse
fiches de ton dossier (trouvées par mots-clés) ────────┘          │
                                                                   └─► vérification en fond (✓ ou point barré + correction)
```

1. **Écouter** : l'app écoute en continu et garde les ~40 dernières secondes de son.
2. **Question** : elle cherche la question dans ce qu'elle vient d'entendre et sur les dernières captures d'écran (sous-titres, chat Teams, document partagé), puis écrit la réponse. **Écran** sert quand la question est écrite à l'écran.
3. La réponse arrive en points rapides (**Court**), puis en texte complet (**Détaillé**).
4. En fond, l'IA **vérifie** chaque affirmation (jusqu'à 3 fois, faute signalée seulement si la majorité la trouve). Un point faux est barré, avec juste en dessous, en vert, la phrase à dire pour te rattraper.
5. La transcription peut se tromper : l'IA propose aussi 2 autres questions possibles (**‹ 1/3 ›**) et prépare leurs réponses.

Trois façons de répondre (dans les réglages) :
- **Sur demande** (conseillé) : réponse seulement quand tu appuies sur Question.
- **Tout seul** : réponse dès que l'autre a fini sa phrase.
- **Après Stop** : enregistre (petite barre discrète), puis répond à tout à l'arrêt.

## Ce qu'il faut

- Windows 10 ou 11 (Edge WebView2, déjà présent dans Windows à jour).
- [Python 3.9+](https://www.python.org/downloads/) avec tkinter (coché par défaut dans l'installateur).
- [Ollama](https://ollama.com/download) : l'app l'installe pour toi au premier lancement (avec winget), sinon installe-le à la main.
- Une carte graphique NVIDIA conseillée. Sans elle, ça marche, mais lentement.

### Modèles selon ta carte graphique

L'app lit la mémoire de ta carte (`nvidia-smi`) et choisit les modèles toute seule. Pour voir ton profil : `python carte.py`.

| Mémoire vidéo | Exemples de cartes | Modèle Ollama (lit l'écran) | Whisper |
|---|---|---|---|
| 12 Go et plus | RTX 3060 12 Go, 3080 Ti, 4070, 4080, 4090 | `qwen3.5:9b` (6,6 Go) | `large-v3` |
| 10 à 11 Go | RTX 3080 10 Go, 2080 Ti | `qwen3.5:9b` | `large-v3-turbo` |
| 8 Go | RTX 3060 Ti, 3070, 4060 | `qwen3.5:4b` (3,3 Go) | `large-v3-turbo` |
| 6 Go | RTX 2060, 3060 portable | `qwen3.5:4b` | `small` |
| moins, ou pas de NVIDIA | | `qwen3.5:2b` (2,7 Go) | `small` (processeur) |

Tu peux choisir un autre modèle dans les réglages : la liste montre tous les modèles installés qui savent lire une image (`qwen3-vl`, `gemma3`…). Les profils sont dans `carte.py` si tu veux les ajuster.

## Installation

1. Installe [Python 3.9+](https://www.python.org/downloads/) (coche « Add python.exe to PATH »).
2. Télécharge ce dépôt (bouton **Code → Download ZIP**, puis décompresse, ou `git clone`).
3. Double-clique sur **`Lancer.bat`**. La première fois, il prépare Python (quelques minutes), puis ouvre l'app.
4. Au premier lancement, l'app affiche **Installer ce qu'il faut** : ta carte graphique, et une liste à cocher avec Ollama (s'il manque), les modèles qui lisent l'écran (celui qui va avec ta carte est coché et marqué « conseillé », ceux trop gros sont signalés) et la reconnaissance vocale. Tu coches, tu cliques **Installer**, tu suis la progression, puis **Commencer**.

Plus tard, pour ajouter un modèle : **Réglages → Installer d'autres modèles**.

Ensuite, `Lancer.bat` ouvre directement l'app. En cas de souci, regarde `journal.txt`. Supprime le dossier `.venv` pour tout réinstaller.

## Personnaliser

- **Qui tu es** : copie `moi.exemple.txt` en `moi.txt` et remplis-le (études, expériences, objectifs). Quand on te pose une question sur toi, l'IA s'en sert. Ce qui n'y est pas, elle le met entre [crochets] pour que tu complètes.
- **Les règles de réponse** : `consigne.exemple.txt` est utilisée par défaut. Pour la modifier (ton métier, le ton, les exemples), copie-la en `consigne.txt`.
- **Un dossier par réunion** : clique sur le titre en haut de la fenêtre → **Choisir un dossier…**. Mets-y tout : documents, sous-dossiers, et une petite note du genre « Je suis l'architecte stagiaire, réunion de chantier avec les clients… ». L'app lit le dossier, et le relit quand tu ajoutes, modifies ou enlèves un fichier. Elle range son travail dans `_assistant/` à l'intérieur, sans jamais toucher à tes fichiers. Un exemple fictif est fourni dans `sujets/Projet Dupont/`.
- Facultatif, à la racine du dossier : `sujet.txt` (règles propres à ce sujet), `fiches.md` (tes propres fiches), `mots_cles.txt` (vocabulaire pour Whisper).

`moi.txt`, `consigne.txt`, `reglages.json` et `journal.txt` restent sur ton PC : ils sont dans `.gitignore`.

`journal.txt` garde, pour le dépannage, ce qui a été entendu et répondu pendant la dernière session. Il reste sur ton PC et il est effacé à chaque lancement.

## Raccourcis (actifs même quand une autre fenêtre est devant)

L'app prend le premier raccourci libre de chaque liste et l'affiche sur le bouton.

| Action | Raccourcis |
|---|---|
| Écouter / Stop | Ctrl+Alt+R, sinon Ctrl+Alt+Q, sinon F9 |
| Question | F8, sinon Ctrl+Alt+E |
| Question écrite à l'écran | F6, sinon Ctrl+Alt+S |
| Autre question possible | F7, sinon Ctrl+Alt+D |
| Court / Détaillé | F10, sinon Ctrl+Alt+W |

## Fichiers

| Fichier | Rôle |
|---|---|
| `Lancer.bat` | Installation et lancement |
| `app_web.py` | La fenêtre : toute la logique en Python, qui envoie l'état à la page |
| `interface/index.html` | La page affichée (HTML/CSS/JS, rien en ligne). Ouverte dans un navigateur, elle montre une démo |
| `app.py` | Ancienne fenêtre tkinter, utilisée si pywebview manque |
| `moteur.py` | Capture du son et de l'écran, Whisper, appels à Ollama, recherche dans les fiches |
| `preparer.py` | Lecture d'un dossier : résumé, fiches en 3 langues, vocabulaire, questions d'entraînement |
| `carte.py` | Choix des modèles selon la carte graphique |
| `installation.py` | Écran du premier lancement : installe Ollama, les modèles cochés et Whisper |
| `consigne.exemple.txt`, `moi.exemple.txt` | Règles de réponse et fiche « qui je suis », à copier et adapter |
| `A_LIRE_POUR_CLAUDE.md` | Notes techniques détaillées (pour toi ou pour une IA de code) |

## Limites

- Windows uniquement (capture du son du PC par WASAPI, raccourcis globaux).
- La qualité dépend du modèle : sur une petite carte, les réponses sont plus courtes et se trompent plus souvent. La vérification aide, mais relis avant de dire.
- La première réponse après le lancement est plus lente (chargement du modèle en mémoire).

## Licence

MIT : libre d'utiliser, modifier et partager. Voir [LICENSE](LICENSE).
