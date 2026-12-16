# Assistant écran

Un assistant en direct pour Windows, **100 % local et gratuit**. Pendant une réunion ou un entretien, il écoute (le son du PC et, si tu veux, ton micro), regarde ton écran, et affiche en quelques secondes la réponse à la question qu'on vient de te poser : à la première personne, prête à être dite.

Tu peux aussi lui donner un dossier avec tous les documents d'un projet (PDF, Word, notes, images, plans). Il le lit avant la réunion, en tire des fiches et des questions d'entraînement, puis s'en sert pour répondre avec les vrais chiffres, noms et décisions.

Avant la réunion, il te fait **t'entraîner** : il pose les questions probables, tu réponds à voix haute, il te note sur 10 et te dit quoi améliorer. Après, il écrit le **compte rendu** : résumé, décisions, choses à faire.

Rien ne part sur Internet : la transcription (Whisper) et l'IA (Ollama) tournent sur ton PC.

<p align="center">
  <img src="docs/repos.png" width="330" alt="Au repos : les questions d'entraînement du dossier">
  <img src="docs/reponse.png" width="330" alt="Une réponse, avec un point faux barré et sa correction en vert">
</p>

> Utilise-le là où c'est permis. Préviens les personnes enregistrées quand la loi ou les règles de la réunion l'exigent, et respecte le règlement des examens.

## Démarrage rapide

1. Installe [Python 3.9 ou plus](https://www.python.org/downloads/) (coche « Add python.exe to PATH »).
2. Télécharge ce dépôt : **Code → Download ZIP**, puis décompresse (ou `git clone`).
3. Double-clique sur **`Lancer.bat`**. La première fois, il prépare Python (quelques minutes), puis ouvre l'app.
4. L'app affiche **Installer ce qu'il faut**. Coche ce que tu veux, clique sur **Installer**, puis sur **Commencer**.
5. Clique sur **Écouter**. Quand on te pose une question, appuie sur **Question** (F8).

## Installation au premier lancement

L'app lit ta carte graphique et te propose une liste à cocher :

- **Ollama**, s'il manque : c'est lui qui fait tourner l'IA. L'app l'installe avec winget, l'outil d'installation de Windows. Sans winget, installe-le depuis [ollama.com/download](https://ollama.com/download).
- **Les modèles qui lisent l'écran** : celui qui va avec ta carte est coché et marqué « conseillé ». Ceux qui sont trop gros pour ta carte sont signalés en orange, ceux que tu as déjà sont marqués « ✓ Installé ».
- **La reconnaissance vocale** (Whisper), dans la taille qui va avec ta carte.

Chaque téléchargement a sa barre de progression. Plus tard, pour ajouter un modèle : **Réglages → Installer d'autres modèles**.

### Modèles selon ta carte graphique

L'app lit la mémoire de ta carte avec `nvidia-smi`. Pour voir ton profil : `.venv\Scripts\python.exe carte.py`.

| Mémoire vidéo | Exemples de cartes | Modèle Ollama (lit l'écran) | Whisper |
|---|---|---|---|
| 12 Go et plus | RTX 3060 12 Go, 3080 Ti, 4070, 4080, 4090 | `qwen3.5:9b` (6,6 Go) | `large-v3` (3,1 Go) |
| 10 à 11 Go | RTX 3080 10 Go, 2080 Ti | `qwen3.5:9b` | `large-v3-turbo` (1,6 Go) |
| 8 Go | RTX 3060 Ti, 3070, 4060 | `qwen3.5:4b` (3,3 Go) | `large-v3-turbo` |
| 6 Go | RTX 2060, 3060 portable | `qwen3.5:4b` | `small` (0,5 Go) |
| moins, ou pas de NVIDIA | | `qwen3.5:2b` (2,7 Go) | `small`, sur le processeur si la carte ne suit pas |

Dans les réglages, tu peux choisir n'importe quel modèle installé qui sait lire une image (`qwen3-vl`, `gemma3`…). Les profils sont dans `carte.py` si tu veux les ajuster.

## Comment ça marche

```
son du PC + micro ──► Whisper (transcription) ──────┐
captures d'écran (3 max) ──────────────────────────►├─► modèle Ollama (lit le texte ET les images) ──► réponse
fiches de ton dossier (trouvées par mots-clés) ─────┘                │
                                                                      ├─► vérification en fond
                                                                      └─► 2 autres questions possibles
```

1. **Écouter** : l'app écoute en continu, transcrit, et capture ton écran régulièrement. Sa propre fenêtre est grisée sur les captures, pour que l'IA ne se lise pas elle-même.
2. **Question** (F8) : l'app cherche la question dans les ~40 dernières secondes de son et sur 3 captures d'écran (sous-titres, chat Teams, document partagé). Elle écrit la question en titre, puis la réponse.
3. **Écran** (F6) : à utiliser quand la question est **écrite** à l'écran (chat, message, diapo). L'app la lit sur la capture actuelle et garde le son comme contexte. Question fait la même chose tout seul quand rien de neuf n'a été dit depuis la dernière réponse.
4. La réponse arrive d'abord en points rapides (**Court**), puis en texte complet (**Détaillé**). F10 passe de l'un à l'autre.
5. Après une Question, l'IA **vérifie** sa réponse en fond, en contrôlant chaque affirmation (environ 5 s). Elle le fait jusqu'à 3 fois et ne signale une faute que si la majorité en trouve une. En haut de la carte s'affiche « ✓ Vérifié » ou « ✕ Erreur corrigée en vert ». Le point faux est barré, et juste en dessous, en vert, s'affiche la phrase à dire pour te rattraper.
6. Tu peux aussi **écrire une question** dans le champ au-dessus des boutons. Pendant l'écoute, ce qui vient d'être dit sert de contexte ; au repos, l'app regarde ton écran et ton dossier.
7. La transcription peut se tromper sur un mot. Après une Question entendue, l'IA propose donc aussi **2 autres questions possibles** (des mots qui sonnent pareil) et prépare leurs réponses en fond. Tu passes de l'une à l'autre avec **‹ 1/3 ›** ou F7.

### Quand répondre (réglages)

- **Sur demande** (conseillé) : l'app écoute en continu et ne répond que quand tu appuies sur Question. C'est le seul mode avec la vérification et les autres questions possibles.
- **Tout seul** : elle répond dès que l'autre a fini sa phrase.
- **Après Stop** : elle enregistre (la fenêtre devient une petite barre pour ne pas cacher l'écran), puis répond à tout quand tu arrêtes.

### Un dossier par réunion

Clique sur le titre en haut de la fenêtre, puis sur **Choisir un dossier…**. Mets-y tout ce qui concerne la réunion, sous-dossiers compris :

- **Documents lus** : PDF, Word (`.docx`), `.txt`, `.md`, `.csv` et images (`.png`, `.jpg`). Les images et les pages de plans sont décrites par le modèle. Au plus 300 documents.
- **Ton rôle** : une petite note du genre « Je suis l'architecte stagiaire, réunion de chantier avec les clients Dupont… ». L'app la retrouve et s'en sert pendant toute la discussion.

L'app lit le dossier toute seule, avec la progression affichée, et le relit quand tu ajoutes, modifies ou enlèves un fichier. Elle range son travail dans un sous-dossier `_assistant/` : un résumé, des fiches en français, néerlandais et anglais, le vocabulaire du sujet, et 15 questions probables avec leurs réponses. Elle ne modifie jamais tes fichiers.

Au repos, la carte montre ces **questions d'entraînement** : clique sur une question pour voir sa réponse. Le menu du titre permet aussi de revenir à **Aucun sujet**, d'ouvrir le dossier ou de le relire en entier.

### S'entraîner avant la réunion

Ouvre une question d'entraînement et clique sur **M'entraîner à voix haute**. Réponds au micro comme en vrai, puis clique sur **J'ai fini**. L'app te donne :
- une **note sur 10** (fond et forme) ;
- ce qui était bien (✓) et ce qui manquait ou était faux (✗), d'après tes documents ;
- en vert, la meilleure réponse à dire ;
- ce qu'elle a entendu, pour vérifier que le micro t'a bien compris.

**Réessayer** ou **Question suivante** pour enchaîner. La dernière note s'affiche à côté de chaque question, avec ta moyenne en haut de la liste : tu vois tout de suite ce qu'il faut retravailler. Les notes restent dans `_assistant/notes.json`.

### Compte rendu

Après une écoute d'au moins quelques phrases, le bouton **Compte rendu** apparaît à côté d'Écouter. L'app écrit le résumé, les décisions, ce que tu dois faire, ce que les autres doivent faire et les questions restées ouvertes. Le compte rendu et la transcription complète sont enregistrés dans `_assistant/comptes_rendus/` du dossier (ou dans `comptes_rendus/` à côté de l'app sans dossier). Au-delà d'environ 45 minutes, seule la fin de la réunion est résumée.

Un exemple fictif est fourni dans `sujets/Projet Dupont/`.

## Personnaliser

- **Qui tu es** : copie `moi.exemple.txt` en `moi.txt` et remplis-le (études, expériences, objectifs, forces et faiblesses). Quand on te pose une question sur toi, l'IA s'en sert. Ce qu'elle ne sait pas, elle le met entre [crochets], pour que tu complètes en le disant.
- **Les règles de réponse** : `consigne.exemple.txt` est utilisée par défaut. Pour changer le métier visé, le ton ou les exemples, copie-la en `consigne.txt` et modifie la copie.
- **Pour un dossier**, facultatif, à sa racine :
  - `sujet.txt` : règles et connaissances propres à ce sujet ;
  - `fiches.md` : tes propres fiches, une par section `## Titre` ;
  - `mots_cles.txt` : le vocabulaire du sujet, pour que Whisper écrive bien les termes. Seulement en français et en anglais.

Ces fichiers sont relus à chaque réponse : tu peux les modifier sans relancer l'app.

### Réglages

| Réglage | Effet |
|---|---|
| Quand répondre | Sur demande, Tout seul ou Après Stop (voir plus haut) |
| Type de discussion | Général, Entretien d'embauche (réponses en méthode STAR : situation, tâche, action, résultat), Réunion de projet (ma position, la raison, la prochaine étape), Vente ou négociation (objection, bénéfice chiffré, étape suivante), Cours ou présentation |
| Langue | Français, Néerlandais, Anglais ou détection automatique : langue de l'écoute et de la réponse |
| Écran | L'écran à capturer, si tu en as plusieurs |
| Écouter aussi mon micro | Ajoute ta voix à la transcription |
| Modèle | Le modèle Ollama utilisé, parmi ceux qui lisent les images |
| Réfléchir avant de répondre | Plus juste sur les questions difficiles, mais nettement plus lent |
| Afficher ce qui a été entendu | Montre la transcription sous la réponse |

Les réglages sont figés pendant l'écoute et retenus d'une fois sur l'autre.

## Raccourcis

Ils marchent même quand une autre fenêtre est devant. Pour chaque action, l'app prend le premier raccourci libre de la liste et l'affiche sur le bouton.

| Action | Raccourcis |
|---|---|
| Écouter / Stop | Ctrl+Alt+R, sinon Ctrl+Alt+Q, sinon F9 |
| Question | F8, sinon Ctrl+Alt+E |
| Question écrite à l'écran | F6, sinon Ctrl+Alt+S |
| Autre question possible | F7, sinon Ctrl+Alt+D |
| Court / Détaillé | Ctrl+Alt+W, sinon F10 |

## Vie privée

- La transcription, les captures et les réponses restent sur ton PC. L'app ne parle qu'à Ollama, sur `127.0.0.1`.
- Internet sert seulement à télécharger Ollama, les modèles et Whisper, quand tu les coches.
- `journal.txt` garde, pour le dépannage, ce qui a été entendu et répondu pendant la dernière session. Il est effacé à chaque lancement.
- `moi.txt`, `consigne.txt`, `reglages.json`, `journal.txt`, les dossiers `_assistant/` (avec tes notes et tes comptes rendus) et `comptes_rendus/` sont dans `.gitignore` : ils ne partent pas si tu publies ta copie.

## En cas de souci

| Problème | Solution |
|---|---|
| `Lancer.bat` dit que Python est introuvable | Installe Python 3.9+ en cochant « Add python.exe to PATH », puis relance |
| L'installation de Python a échoué | Lis le message, puis supprime le dossier `.venv` et relance pour tout refaire |
| « Ollama ne démarre pas » | Ouvre Ollama à la main (menu Démarrer), puis relance l'app |
| Réponses lentes | Prends un modèle plus petit dans les réglages, ou coupe « Réfléchir avant de répondre » |
| Un raccourci ne marche pas | Un autre programme le tient déjà : l'app prend le suivant de la liste, affiché sur le bouton |
| La fenêtre est vide ou blanche | Mets à jour Windows (Edge WebView2). L'ancienne fenêtre se lance avec `.venv\Scripts\python.exe app.py` |
| Autre chose | Regarde `journal.txt` |

**Mettre à jour** : `git pull`, ou retélécharge le ZIP par-dessus. Tes fichiers personnels ne sont pas écrasés, puisqu'ils ne sont pas dans le dépôt.

## Fichiers

| Fichier | Rôle |
|---|---|
| `Lancer.bat` | Prépare Python au premier lancement, puis ouvre l'app |
| `app_web.py` | La fenêtre : toute la logique en Python, qui envoie un état à la page |
| `interface/index.html` | La page affichée (HTML, CSS, JavaScript, rien en ligne). Ouverte dans un navigateur, elle montre une démo |
| `moteur.py` | Capture du son et de l'écran, Whisper, appels à Ollama, recherche dans les fiches, vérification |
| `preparer.py` | Lecture d'un dossier : résumé, fiches en 3 langues, vocabulaire, questions d'entraînement |
| `carte.py` | Choix des modèles selon la carte graphique |
| `installation.py` | Écran du premier lancement : installe Ollama, les modèles cochés et Whisper |
| `app.py` | Ancienne fenêtre tkinter, utilisée si pywebview manque |
| `consigne.exemple.txt`, `moi.exemple.txt` | Règles de réponse et fiche « qui je suis », à copier et adapter |
| `sujets/Projet Dupont/` | Exemple de dossier fictif |
| `A_LIRE_POUR_CLAUDE.md` | Notes techniques détaillées, pour toi ou pour une IA de code |

## Limites

- Windows uniquement : la capture du son du PC (WASAPI) et les raccourcis globaux sont propres à Windows.
- La qualité dépend du modèle : sur une petite carte, les réponses se trompent plus souvent. La vérification aide, mais relis avant de dire.
- La première réponse après le lancement est plus lente, le temps de charger le modèle en mémoire.

## Licence

MIT : libre d'utiliser, de modifier et de partager. Voir [LICENSE](LICENSE).
