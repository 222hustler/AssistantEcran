"""Modèles conseillés selon la carte graphique (mémoire vidéo NVIDIA lue avec nvidia-smi).
Lancer :  python carte.py   -> affiche la carte, le profil et le modèle Ollama à télécharger."""
import subprocess

# (mémoire vidéo minimale en Go, modèle Ollama qui lit l'écran, Whisper sur la carte, nom du profil)
# Whisper large-v3 prend ~2,5 Go, turbo ~1,6 Go, small ~0,5 Go ; il faut aussi ~1 Go pour le contexte.
PROFILS = (
    (11.5, "qwen3.5:9b", "large-v3", "12 Go et plus (RTX 3060 12 Go, 3080 Ti, 4070, 4080, 4090…)"),
    (9.5, "qwen3.5:9b", "large-v3-turbo", "10 à 11 Go (RTX 3080 10 Go, 2080 Ti…)"),
    (7.5, "qwen3.5:4b", "large-v3-turbo", "8 Go (RTX 3060 Ti, 3070, 4060, 4060 Ti 8 Go…)"),
    (5.5, "qwen3.5:4b", "small", "6 Go (RTX 2060, 3060 portable…)"),
    (0, "qwen3.5:2b", "small", "moins de 6 Go ou pas de carte NVIDIA (lent)"),
)


def memoire_video():
    """(nom de la carte, Go) de la plus grosse carte NVIDIA, ou (None, 0)."""
    try:
        sortie = subprocess.run(["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader,nounits"],
                                capture_output=True, text=True, timeout=10,
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
        cartes = [(n.strip(), int(m) / 1024) for n, m in (l.rsplit(",", 1) for l in sortie.strip().splitlines())]
        return max(cartes, key=lambda c: c[1])
    except Exception:          # pas de carte NVIDIA, pas de pilote, sortie inattendue
        return None, 0


def profil(go=None):
    """(modèle Ollama, Whisper, description) pour cette mémoire vidéo (lue sur la carte si go=None)."""
    if go is None:
        go = memoire_video()[1]
    return next(p[1:] for p in PROFILS if go >= p[0])


assert profil(12)[0] == "qwen3.5:9b" and profil(8)[1] == "large-v3-turbo" and profil(0)[0] == "qwen3.5:2b"

if __name__ == "__main__":
    import sys
    nom, go = memoire_video()
    if "--modele" in sys.argv:          # pour Lancer.bat : juste le nom du modèle
        sys.exit(print(profil(go)[0]))
    modele, whisper, texte = profil(go)
    print("Carte : %s (%.0f Go)" % (nom, go) if nom else "Carte : aucune carte NVIDIA trouvée")
    print("Profil : %s\nModèle conseillé : %s\nWhisper : %s" % (texte, modele, whisper))
