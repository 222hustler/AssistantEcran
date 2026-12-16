"""Installation au premier lancement : Ollama, un ou plusieurs modèles qui lisent l'écran, Whisper.
La fenêtre montre la liste (elements), la personne coche, puis installer() fait tout avec la progression."""
import json
import os
import shutil
import subprocess
import threading
import time

import carte

# modèles proposés : (nom Ollama, taille en Go, mémoire vidéo conseillée en Go, description)
MODELES = (
    ("qwen3.5:9b", 6.6, 10, "le plus juste, lit très bien l'écran"),
    ("qwen3.5:4b", 3.3, 6, "bon compromis pour 6 à 8 Go"),
    ("qwen3.5:2b", 2.7, 0, "léger, pour les petites cartes ou sans carte"),
    ("gemma3:12b", 8.2, 12, "autre famille, bon en français"),
)
WHISPER_GO = {"large-v3": 3.1, "large-v3-turbo": 1.6, "small": 0.5}
OLLAMA_URL = "http://127.0.0.1:11434"


def ollama_exe():
    """Chemin d'ollama.exe, même juste après l'installation (le PATH de l'appli n'est pas encore à jour)."""
    return shutil.which("ollama") or next((p for p in (
        os.path.expandvars(r"%LOCALAPPDATA%\Programs\Ollama\ollama.exe"),
        os.path.expandvars(r"%ProgramFiles%\Ollama\ollama.exe")) if os.path.exists(p)), None)


def whisper_present(nom):
    from faster_whisper.utils import download_model
    try:
        download_model(nom, local_files_only=True)
        return True
    except Exception:
        return False


def elements(installes):
    """La liste à cocher. installes = modèles Ollama déjà là (noms)."""
    nom_carte, go = carte.memoire_video()
    conseille, whisper, _ = carte.profil(go)
    liste = []
    if not ollama_exe():
        liste.append({"id": "ollama", "nom": "Ollama", "detail": "fait tourner l'IA sur ton PC (gratuit)",
                      "taille": "1 Go", "coche": True, "obligatoire": True})
    for nom, taille, besoin, detail in MODELES:
        deja = nom in installes or nom + ":latest" in installes
        liste.append({"id": nom, "nom": nom, "detail": detail, "taille": "%.1f Go" % taille,
                      "coche": nom == conseille and not deja, "installe": deja, "conseille": nom == conseille,
                      "avertissement": "trop gros pour ta carte, sera lent" if go and go < besoin else ""})
    if not whisper_present(whisper):
        liste.append({"id": "whisper:" + whisper, "nom": "Reconnaissance vocale",
                      "detail": "Whisper %s, transforme le son en texte" % whisper,
                      "taille": "%.1f Go" % WHISPER_GO.get(whisper, 1), "coche": True, "obligatoire": True})
    for e in liste:
        e.update(progression=None, etat="installe" if e.get("installe") else "", message="")
    texte = "%s · %.0f Go" % (nom_carte, go) if nom_carte else "Pas de carte NVIDIA trouvée"
    return texte, liste


def il_manque(installes_vision):
    """Faut-il montrer l'installation ? (pas d'Ollama, aucun modèle qui lit l'écran, ou pas de Whisper)"""
    return not ollama_exe() or not installes_vision or not whisper_present(carte.profil()[1])


def installer(liste, signaler, annule):
    """Installe ce qui est coché, dans l'ordre. signaler(id, progression 0..1 ou None, etat, message)."""
    import requests
    http = requests.Session()
    http.trust_env = False
    for e in [e for e in liste if e["coche"] and e["etat"] != "installe"]:
        if annule.is_set():
            return
        i = e["id"]
        signaler(i, None, "encours", "")
        try:
            if i == "ollama":
                _installer_ollama(signaler)
            elif i.startswith("whisper:"):
                _telecharger_whisper(i.split(":", 1)[1], signaler, annule)
            else:
                _demarrer_ollama(http)
                with http.post(OLLAMA_URL + "/api/pull", json={"model": i, "stream": True}, stream=True,
                               timeout=(10, 600)) as r:
                    r.raise_for_status()
                    for ligne in r.iter_lines():
                        if annule.is_set():
                            return
                        d = json.loads(ligne or "{}")
                        if d.get("error"):
                            raise RuntimeError(d["error"])
                        if d.get("total"):
                            signaler(i, d.get("completed", 0) / d["total"], "encours", "")
            signaler(i, 1, "installe", "")
        except Exception as x:
            signaler(i, None, "erreur", str(x)[:200])


def _installer_ollama(signaler):
    if not shutil.which("winget"):
        raise RuntimeError("winget est absent : installe Ollama depuis ollama.com/download")
    r = subprocess.run(["winget", "install", "--id", "Ollama.Ollama", "-e", "--silent",
                        "--accept-package-agreements", "--accept-source-agreements"],
                       capture_output=True, text=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if not ollama_exe():
        raise RuntimeError("l'installation d'Ollama a échoué (%s)" % (r.stdout or r.stderr).strip()[-150:])


def _demarrer_ollama(http):
    try:
        if http.get(OLLAMA_URL + "/api/version", timeout=2).ok:
            return
    except Exception:
        pass
    exe = ollama_exe()
    if not exe:
        raise RuntimeError("Ollama n'est pas installé")
    subprocess.Popen([exe, "serve"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    for _ in range(40):
        time.sleep(0.5)
        try:
            if http.get(OLLAMA_URL + "/api/version", timeout=2).ok:
                return
        except Exception:
            pass
    raise RuntimeError("Ollama ne démarre pas")


def _telecharger_whisper(nom, signaler, annule):
    """Pas de progression dans huggingface : on mesure ce qui arrive dans le cache."""
    from faster_whisper.utils import _MODELS, download_model
    from huggingface_hub.constants import HF_HUB_CACHE
    dossier = os.path.join(HF_HUB_CACHE, "models--" + _MODELS[nom].replace("/", "--"))
    total = WHISPER_GO.get(nom, 1) * 1024 ** 3
    fini = threading.Event()

    def suivre():
        while not fini.wait(0.5):
            taille = sum(os.path.getsize(os.path.join(d, f)) for d, _, fs in os.walk(dossier) for f in fs
                         if not os.path.islink(os.path.join(d, f))) if os.path.isdir(dossier) else 0
            signaler("whisper:" + nom, min(0.99, taille / total), "encours", "")
    threading.Thread(target=suivre, daemon=True).start()
    try:
        download_model(nom)
    finally:
        fini.set()
