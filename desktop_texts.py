"""Texts of the Windows interface that differ from i18n.py.

ALIGN: the wording of the Android app, for every text that exists on both (so both apps say the same thing, in the 6 languages);
TEXTS: texts that only exist since the last updates (settings: notifications, notes, version and update check, translation errors).
Everything is injected into i18n.I18N, so T(\"key\") finds it like any other text."""

import urllib.error

import i18n

ALIGN = {
    "en": {
        "no_game": "No game detected",
        "f_all": "All",
        "f_todo": "Locked",
        "f_done": "Unlocked",
        "f_miss": "Missable",
        "updating": "Updating…",
        "last_update": "Updated {t}",
        "error": "Error: {e}",
        "progress": "{d}/{t} achievements • {gp}/{tp} pts • {p}%",
        "earned_hc": "HARDCORE",
        "earned_sc": "softcore",
        "sc_only": "Softcore only (not counted)",
        "toast": "🏆 Achievement unlocked!",
        "f_toast": "👤 {u} unlocked an achievement!",
        "s_title": "Settings",
        "s_user": "Username",
        "s_key": "API key",
        "s_trlang": "Translation language",
        "s_uilang": "App language",
        "save": "Save",
        "loading": "Loading…",
        "tab_ach": "🏆 Achievements",
        "tab_duel": "⚔ Duel",
        "tab_group": "👥 Group",
        "duel_user": "Friend's username",
        "duel_go": "Compare",
        "duel_stop": "✕ Stop",
        "duel_empty": "Enter a friend's username to compare your progress on this game.",
        "duel_lead": "{n} leads by {d} achievements",
        "duel_tie": "Tied at {d} achievements",
        "g_user": "Add a player",
        "g_add": "Add",
        "g_empty": "No players yet. Add usernames above to follow them together.",
        "se_title": "Find a game",
        "se_all": "All consoles",
        "se_name": "Game name or ID",
        "se_auto": "↺ Last played game (automatic)",
        "se_index": "Indexing {i}/{n}…",
        "se_results": "{n} results",
        "se_none": "No game found.",
        "se_ach": "{n} achievements",
        "note_title": "✎ My notes",
        "note_saved": "Saved ✓",
        "comments": "💬 Comments",
        "no_comments": "No comments for this achievement.",
        "s_uisys": "Auto (system)",
        "c_info": "{n} comments shown out of {t}, newest first",
        "pts_line": "{p} pts • {r} RetroPoints",
        "translating": "Translating…"
    },
    "fr": {
        "no_game": "Aucun jeu détecté",
        "f_all": "Tous",
        "f_todo": "À débloquer",
        "f_done": "Débloqués",
        "f_miss": "Manquable",
        "updating": "Mise à jour…",
        "last_update": "Mis à jour à {t}",
        "error": "Erreur : {e}",
        "progress": "{d}/{t} succès • {gp}/{tp} pts • {p}%",
        "earned_hc": "HARDCORE",
        "earned_sc": "softcore",
        "sc_only": "Softcore uniquement (non compté)",
        "toast": "🏆 Succès débloqué !",
        "f_toast": "👤 {u} a débloqué un succès !",
        "s_title": "Réglages",
        "s_user": "Pseudo",
        "s_key": "Clé API",
        "s_trlang": "Langue de traduction",
        "s_uilang": "Langue de l'application",
        "save": "Enregistrer",
        "loading": "Chargement…",
        "tab_ach": "🏆 Succès",
        "tab_duel": "⚔ Duel",
        "tab_group": "👥 Groupe",
        "duel_user": "Pseudo de l'ami",
        "duel_go": "Comparer",
        "duel_stop": "✕ Arrêter",
        "duel_empty": "Saisissez le pseudo d'un ami pour comparer vos progrès sur ce jeu.",
        "duel_lead": "{n} mène de {d} succès",
        "duel_tie": "Égalité à {d} succès",
        "g_user": "Ajouter un joueur",
        "g_add": "Ajouter",
        "g_empty": "Aucun joueur pour l'instant. Ajoutez des pseudos pour les suivre ensemble.",
        "se_title": "Rechercher un jeu",
        "se_all": "Toutes les consoles",
        "se_name": "Nom ou ID du jeu",
        "se_auto": "↺ Dernier jeu joué (automatique)",
        "se_index": "Indexation {i}/{n}…",
        "se_results": "{n} résultats",
        "se_none": "Aucun jeu trouvé.",
        "se_ach": "{n} succès",
        "note_title": "✎ Mes notes",
        "note_saved": "Enregistré ✓",
        "comments": "💬 Commentaires",
        "no_comments": "Aucun commentaire pour ce succès.",
        "s_uisys": "Auto (système)",
        "c_info": "{n} commentaires affichés sur {t}, les plus récents d'abord",
        "pts_line": "{p} pts • {r} RetroPoints",
        "translating": "Traduction en cours…"
    },
    "es": {
        "no_game": "Ningún juego detectado",
        "f_all": "Todos",
        "f_todo": "Por desbloquear",
        "f_done": "Desbloqueados",
        "f_miss": "Perdibles",
        "updating": "Actualizando…",
        "last_update": "Actualizado a las {t}",
        "error": "Error: {e}",
        "progress": "{d}/{t} logros • {gp}/{tp} pts • {p}%",
        "earned_hc": "HARDCORE",
        "earned_sc": "softcore",
        "sc_only": "Solo softcore (no cuenta)",
        "toast": "🏆 ¡Logro desbloqueado!",
        "f_toast": "👤 ¡{u} ha desbloqueado un logro!",
        "s_title": "Ajustes",
        "s_user": "Usuario",
        "s_key": "Clave API",
        "s_trlang": "Idioma de traducción",
        "s_uilang": "Idioma de la aplicación",
        "save": "Guardar",
        "loading": "Cargando…",
        "tab_ach": "🏆 Logros",
        "tab_duel": "⚔ Duelo",
        "tab_group": "👥 Grupo",
        "duel_user": "Usuario del amigo",
        "duel_go": "Comparar",
        "duel_stop": "✕ Detener",
        "duel_empty": "Introduce el usuario de un amigo para comparar vuestro progreso en este juego.",
        "duel_lead": "{n} va por delante por {d} logros",
        "duel_tie": "Empate a {d} logros",
        "g_user": "Añadir un jugador",
        "g_add": "Añadir",
        "g_empty": "Aún no hay jugadores. Añade usuarios para seguirlos juntos.",
        "se_title": "Buscar un juego",
        "se_all": "Todas las consolas",
        "se_name": "Nombre o ID del juego",
        "se_auto": "↺ Último juego jugado (automático)",
        "se_index": "Indexando {i}/{n}…",
        "se_results": "{n} resultados",
        "se_none": "Ningún juego encontrado.",
        "se_ach": "{n} logros",
        "note_title": "✎ Mis notas",
        "note_saved": "Guardado ✓",
        "comments": "💬 Comentarios",
        "no_comments": "Sin comentarios para este logro.",
        "s_uisys": "Auto (sistema)",
        "c_info": "{n} comentarios mostrados de {t}, los más recientes primero",
        "pts_line": "{p} pts • {r} RetroPoints",
        "translating": "Traduciendo…"
    },
    "de": {
        "no_game": "Kein Spiel erkannt",
        "f_all": "Alle",
        "f_todo": "Gesperrt",
        "f_done": "Freigeschaltet",
        "f_miss": "Verpassbar",
        "updating": "Aktualisiere…",
        "last_update": "Aktualisiert um {t}",
        "error": "Fehler: {e}",
        "progress": "{d}/{t} Erfolge • {gp}/{tp} Pkt. • {p}%",
        "earned_hc": "HARDCORE",
        "earned_sc": "Softcore",
        "sc_only": "Nur Softcore (zählt nicht)",
        "toast": "🏆 Erfolg freigeschaltet!",
        "f_toast": "👤 {u} hat einen Erfolg freigeschaltet!",
        "s_title": "Einstellungen",
        "s_user": "Benutzername",
        "s_key": "API-Schlüssel",
        "s_trlang": "Übersetzungssprache",
        "s_uilang": "App-Sprache",
        "save": "Speichern",
        "loading": "Lädt…",
        "tab_ach": "🏆 Erfolge",
        "tab_duel": "⚔ Duell",
        "tab_group": "👥 Gruppe",
        "duel_user": "Benutzername des Freundes",
        "duel_go": "Vergleichen",
        "duel_stop": "✕ Beenden",
        "duel_empty": "Gib den Benutzernamen eines Freundes ein, um den Fortschritt in diesem Spiel zu vergleichen.",
        "duel_lead": "{n} führt mit {d} Erfolgen",
        "duel_tie": "Gleichstand bei {d} Erfolgen",
        "g_user": "Spieler hinzufügen",
        "g_add": "Hinzufügen",
        "g_empty": "Noch keine Spieler. Füge Benutzernamen hinzu, um sie gemeinsam zu verfolgen.",
        "se_title": "Spiel suchen",
        "se_all": "Alle Konsolen",
        "se_name": "Spielname oder ID",
        "se_auto": "↺ Zuletzt gespieltes Spiel (automatisch)",
        "se_index": "Indexiere {i}/{n}…",
        "se_results": "{n} Ergebnisse",
        "se_none": "Kein Spiel gefunden.",
        "se_ach": "{n} Erfolge",
        "note_title": "✎ Meine Notizen",
        "note_saved": "Gespeichert ✓",
        "comments": "💬 Kommentare",
        "no_comments": "Keine Kommentare zu diesem Erfolg.",
        "s_uisys": "Auto (System)",
        "c_info": "{n} von {t} Kommentaren angezeigt, neueste zuerst",
        "pts_line": "{p} Pkt. • {r} RetroPoints",
        "translating": "Übersetze…"
    },
    "it": {
        "no_game": "Nessun gioco rilevato",
        "f_all": "Tutti",
        "f_todo": "Da sbloccare",
        "f_done": "Sbloccati",
        "f_miss": "Mancabili",
        "updating": "Aggiornamento…",
        "last_update": "Aggiornato alle {t}",
        "error": "Errore: {e}",
        "progress": "{d}/{t} obiettivi • {gp}/{tp} pt • {p}%",
        "earned_hc": "HARDCORE",
        "earned_sc": "softcore",
        "sc_only": "Solo softcore (non conta)",
        "toast": "🏆 Obiettivo sbloccato!",
        "f_toast": "👤 {u} ha sbloccato un obiettivo!",
        "s_title": "Impostazioni",
        "s_user": "Nome utente",
        "s_key": "Chiave API",
        "s_trlang": "Lingua di traduzione",
        "s_uilang": "Lingua dell'app",
        "save": "Salva",
        "loading": "Caricamento…",
        "tab_ach": "🏆 Obiettivi",
        "tab_duel": "⚔ Sfida",
        "tab_group": "👥 Gruppo",
        "duel_user": "Nome utente dell'amico",
        "duel_go": "Confronta",
        "duel_stop": "✕ Interrompi",
        "duel_empty": "Inserisci il nome utente di un amico per confrontare i progressi in questo gioco.",
        "duel_lead": "{n} è avanti di {d} obiettivi",
        "duel_tie": "Parità a {d} obiettivi",
        "g_user": "Aggiungi un giocatore",
        "g_add": "Aggiungi",
        "g_empty": "Ancora nessun giocatore. Aggiungi nomi utente per seguirli insieme.",
        "se_title": "Cerca un gioco",
        "se_all": "Tutte le console",
        "se_name": "Nome o ID del gioco",
        "se_auto": "↺ Ultimo gioco giocato (automatico)",
        "se_index": "Indicizzazione {i}/{n}…",
        "se_results": "{n} risultati",
        "se_none": "Nessun gioco trovato.",
        "se_ach": "{n} obiettivi",
        "note_title": "✎ Le mie note",
        "note_saved": "Salvato ✓",
        "comments": "💬 Commenti",
        "no_comments": "Nessun commento per questo obiettivo.",
        "s_uisys": "Auto (sistema)",
        "c_info": "{n} commenti mostrati su {t}, i più recenti prima",
        "pts_line": "{p} pt • {r} RetroPoints",
        "translating": "Traduzione in corso…"
    },
    "pt": {
        "no_game": "Nenhum jogo detetado",
        "f_all": "Todas",
        "f_todo": "Por desbloquear",
        "f_done": "Desbloqueadas",
        "f_miss": "Perdíveis",
        "updating": "A atualizar…",
        "last_update": "Atualizado às {t}",
        "error": "Erro: {e}",
        "progress": "{d}/{t} conquistas • {gp}/{tp} pts • {p}%",
        "earned_hc": "HARDCORE",
        "earned_sc": "softcore",
        "sc_only": "Apenas softcore (não conta)",
        "toast": "🏆 Conquista desbloqueada!",
        "f_toast": "👤 {u} desbloqueou uma conquista!",
        "s_title": "Definições",
        "s_user": "Utilizador",
        "s_key": "Chave API",
        "s_trlang": "Idioma de tradução",
        "s_uilang": "Idioma da aplicação",
        "save": "Guardar",
        "loading": "A carregar…",
        "tab_ach": "🏆 Conquistas",
        "tab_duel": "⚔ Duelo",
        "tab_group": "👥 Grupo",
        "duel_user": "Utilizador do amigo",
        "duel_go": "Comparar",
        "duel_stop": "✕ Parar",
        "duel_empty": "Introduza o utilizador de um amigo para comparar o progresso neste jogo.",
        "duel_lead": "{n} está à frente por {d} conquistas",
        "duel_tie": "Empate a {d} conquistas",
        "g_user": "Adicionar um jogador",
        "g_add": "Adicionar",
        "g_empty": "Ainda sem jogadores. Adicione utilizadores para os acompanhar em conjunto.",
        "se_title": "Procurar um jogo",
        "se_all": "Todas as consolas",
        "se_name": "Nome ou ID do jogo",
        "se_auto": "↺ Último jogo jogado (automático)",
        "se_index": "A indexar {i}/{n}…",
        "se_results": "{n} resultados",
        "se_none": "Nenhum jogo encontrado.",
        "se_ach": "{n} conquistas",
        "note_title": "✎ As minhas notas",
        "note_saved": "Guardado ✓",
        "comments": "💬 Comentários",
        "no_comments": "Sem comentários nesta conquista.",
        "s_uisys": "Auto (sistema)",
        "c_info": "{n} comentários mostrados de {t}, os mais recentes primeiro",
        "pts_line": "{p} pts • {r} RetroPoints",
        "translating": "A traduzir…"
    }
}

TEXTS = {
    "en": {
        "s_notify": "Unlock notifications",
        "s_notes": "Personal notes",
        "s_notes_export": "Export notes",
        "s_notes_import": "Import notes",
        "n_export_ok": "{n} notes exported ✓",
        "n_export_none": "No notes to export.",
        "n_import_ok": "Imported: {a} added, {m} merged, {u} unchanged",
        "n_import_bad": "This file is not a notes file.",
        "n_error": "Error: {e}",
        "tr_error": "Translation unavailable ({e})",
        "s_version": "Version {v}",
        "s_update_check": "Check for updates",
        "s_update_hint": "Checks the GitHub releases of the project",
        "s_update_get": "Download version {v}",
        "upd_checking": "Checking…",
        "upd_uptodate": "You are up to date (version {v})",
        "upd_available": "Version {v} is available",
        "upd_noexe": "No .exe found in the GitHub releases",
        "upd_error": "Update check failed ({e})"
    },
    "fr": {
        "s_notify": "Notifications de succès",
        "s_notes": "Notes personnelles",
        "s_notes_export": "Exporter les notes",
        "s_notes_import": "Importer les notes",
        "n_export_ok": "{n} notes exportées ✓",
        "n_export_none": "Aucune note à exporter.",
        "n_import_ok": "Importé : {a} ajoutées, {m} fusionnées, {u} inchangées",
        "n_import_bad": "Ce fichier n'est pas un fichier de notes.",
        "n_error": "Erreur : {e}",
        "tr_error": "Traduction indisponible ({e})",
        "s_version": "Version {v}",
        "s_update_check": "Rechercher une mise à jour",
        "s_update_hint": "Interroge les releases GitHub du projet",
        "s_update_get": "Télécharger la version {v}",
        "upd_checking": "Recherche en cours…",
        "upd_uptodate": "Vous êtes à jour (version {v})",
        "upd_available": "La version {v} est disponible",
        "upd_noexe": "Aucun .exe trouvé dans les releases GitHub",
        "upd_error": "Échec de la recherche ({e})"
    },
    "es": {
        "s_notify": "Notificaciones de logros",
        "s_notes": "Notas personales",
        "s_notes_export": "Exportar notas",
        "s_notes_import": "Importar notas",
        "n_export_ok": "{n} notas exportadas ✓",
        "n_export_none": "No hay notas para exportar.",
        "n_import_ok": "Importado: {a} añadidas, {m} combinadas, {u} sin cambios",
        "n_import_bad": "Este archivo no es un archivo de notas.",
        "n_error": "Error: {e}",
        "tr_error": "Traducción no disponible ({e})",
        "s_version": "Versión {v}",
        "s_update_check": "Buscar actualizaciones",
        "s_update_hint": "Consulta las releases de GitHub del proyecto",
        "s_update_get": "Descargar la versión {v}",
        "upd_checking": "Buscando…",
        "upd_uptodate": "Estás al día (versión {v})",
        "upd_available": "La versión {v} está disponible",
        "upd_noexe": "No se encontró ningún .exe en las releases de GitHub",
        "upd_error": "Error al buscar actualizaciones ({e})"
    },
    "de": {
        "s_notify": "Erfolgsbenachrichtigungen",
        "s_notes": "Persönliche Notizen",
        "s_notes_export": "Notizen exportieren",
        "s_notes_import": "Notizen importieren",
        "n_export_ok": "{n} Notizen exportiert ✓",
        "n_export_none": "Keine Notizen zum Exportieren.",
        "n_import_ok": "Importiert: {a} neu, {m} zusammengeführt, {u} unverändert",
        "n_import_bad": "Diese Datei ist keine Notizdatei.",
        "n_error": "Fehler: {e}",
        "tr_error": "Übersetzung nicht verfügbar ({e})",
        "s_version": "Version {v}",
        "s_update_check": "Nach Updates suchen",
        "s_update_hint": "Fragt die GitHub-Releases des Projekts ab",
        "s_update_get": "Version {v} herunterladen",
        "upd_checking": "Suche läuft…",
        "upd_uptodate": "Du bist auf dem neuesten Stand (Version {v})",
        "upd_available": "Version {v} ist verfügbar",
        "upd_noexe": "Keine .exe in den GitHub-Releases gefunden",
        "upd_error": "Update-Suche fehlgeschlagen ({e})"
    },
    "it": {
        "s_notify": "Notifiche degli obiettivi",
        "s_notes": "Note personali",
        "s_notes_export": "Esporta note",
        "s_notes_import": "Importa note",
        "n_export_ok": "{n} note esportate ✓",
        "n_export_none": "Nessuna nota da esportare.",
        "n_import_ok": "Importato: {a} aggiunte, {m} unite, {u} invariate",
        "n_import_bad": "Questo file non è un file di note.",
        "n_error": "Errore: {e}",
        "tr_error": "Traduzione non disponibile ({e})",
        "s_version": "Versione {v}",
        "s_update_check": "Cerca aggiornamenti",
        "s_update_hint": "Interroga le release GitHub del progetto",
        "s_update_get": "Scarica la versione {v}",
        "upd_checking": "Ricerca in corso…",
        "upd_uptodate": "Sei aggiornato (versione {v})",
        "upd_available": "La versione {v} è disponibile",
        "upd_noexe": "Nessun .exe trovato nelle release di GitHub",
        "upd_error": "Ricerca non riuscita ({e})"
    },
    "pt": {
        "s_notify": "Notificações de conquistas",
        "s_notes": "Notas pessoais",
        "s_notes_export": "Exportar notas",
        "s_notes_import": "Importar notas",
        "n_export_ok": "{n} notas exportadas ✓",
        "n_export_none": "Nenhuma nota para exportar.",
        "n_import_ok": "Importado: {a} adicionadas, {m} combinadas, {u} inalteradas",
        "n_import_bad": "Este ficheiro não é um ficheiro de notas.",
        "n_error": "Erro: {e}",
        "tr_error": "Tradução indisponível ({e})",
        "s_version": "Versão {v}",
        "s_update_check": "Procurar atualizações",
        "s_update_hint": "Consulta as releases do GitHub do projeto",
        "s_update_get": "Transferir a versão {v}",
        "upd_checking": "A procurar…",
        "upd_uptodate": "Está atualizado (versão {v})",
        "upd_available": "A versão {v} está disponível",
        "upd_noexe": "Nenhum .exe encontrado nas releases do GitHub",
        "upd_error": "Falha ao procurar atualizações ({e})"
    }
}

for _lang in TEXTS:
    i18n.I18N.setdefault(_lang, {}).update(ALIGN.get(_lang, {}))
    i18n.I18N[_lang].update(TEXTS[_lang])


# Text of the achievement window for an achievement that is not unlocked yet (same wording as the Android app)
_NOT_EARNED = {'en': 'Not unlocked yet', 'fr': 'Pas encore débloqué', 'es': 'Aún no desbloqueado', 'de': 'Noch nicht freigeschaltet', 'it': 'Non ancora sbloccato', 'pt': 'Ainda não desbloqueada'}
for _lang, _text in _NOT_EARNED.items():
    i18n.I18N.setdefault(_lang, {})["not_earned"] = _text


# Texts of the 'test notification' button of the settings (same wording as the Android app)
_TEST_NOTIF = {'en': {'s_test_notif': 'Send a test notification', 'notif_test': 'Notifications work.'}, 'fr': {'s_test_notif': 'Envoyer une notification de test', 'notif_test': 'Les notifications fonctionnent.'}, 'es': {'s_test_notif': 'Enviar una notificación de prueba', 'notif_test': 'Las notificaciones funcionan.'}, 'de': {'s_test_notif': 'Testbenachrichtigung senden', 'notif_test': 'Benachrichtigungen funktionieren.'}, 'it': {'s_test_notif': 'Invia una notifica di prova', 'notif_test': 'Le notifiche funzionano.'}, 'pt': {'s_test_notif': 'Enviar uma notificação de teste', 'notif_test': 'As notificações funcionam.'}}
for _lang, _texts in _TEST_NOTIF.items():
    i18n.I18N.setdefault(_lang, {}).update(_texts)


# Readable network / API errors (same wording as the Android app); see friendly_error() below
_NET_ERRORS = {
    "en": {"err_key": "Invalid username or API key", "err_rate": "Too many requests, try again later", "err_server": "Server error ({c})", "err_net": "No Internet connection"},
    "fr": {"err_key": "Pseudo ou clé API invalide", "err_rate": "Trop de requêtes, réessayez plus tard", "err_server": "Erreur du serveur ({c})", "err_net": "Pas de connexion à Internet"},
    "es": {"err_key": "Usuario o clave API no válidos", "err_rate": "Demasiadas solicitudes, inténtalo más tarde", "err_server": "Error del servidor ({c})", "err_net": "Sin conexión a Internet"},
    "de": {"err_key": "Ungültiger Benutzername oder API-Schlüssel", "err_rate": "Zu viele Anfragen, bitte später erneut versuchen", "err_server": "Serverfehler ({c})", "err_net": "Keine Internetverbindung"},
    "it": {"err_key": "Nome utente o chiave API non validi", "err_rate": "Troppe richieste, riprova più tardi", "err_server": "Errore del server ({c})", "err_net": "Nessuna connessione a Internet"},
    "pt": {"err_key": "Utilizador ou chave API inválidos", "err_rate": "Demasiados pedidos, tente mais tarde", "err_server": "Erro do servidor ({c})", "err_net": "Sem ligação à Internet"},
}
for _lang, _texts in _NET_ERRORS.items():
    i18n.I18N.setdefault(_lang, {}).update(_texts)


_REFRESH_KEY_TEXT = {
    "en": "Refresh shortcut (click, then press a key)",
    "fr": "Raccourci Actualiser (clic, puis une touche)",
    "es": "Atajo de Actualizar (clic y pulsa una tecla)",
    "de": "Tastenkürzel Aktualisieren (klicken, Taste drücken)",
    "it": "Scorciatoia Aggiorna (clic, poi premi un tasto)",
    "pt": "Atalho Atualizar (clique e prima uma tecla)",
}
for _lang, _text in _REFRESH_KEY_TEXT.items():
    i18n.I18N.setdefault(_lang, {})["s_refresh_key"] = _text

_HOTKEY_BUSY = {
    "en": "Shortcut {k} is already used by another program",
    "fr": "Le raccourci {k} est déjà utilisé par un autre programme",
    "es": "El atajo {k} ya lo usa otro programa",
    "de": "Das Kürzel {k} wird bereits von einem anderen Programm verwendet",
    "it": "La scorciatoia {k} è già usata da un altro programma",
    "pt": "O atalho {k} já é usado por outro programa",
}
for _lang, _text in _HOTKEY_BUSY.items():
    i18n.I18N.setdefault(_lang, {})["hotkey_busy"] = _text

# Translation services (settings): preferred service, DeepL and LibreTranslate keys (same wording as the Android app)
_TR_SERVICES = {
    "en": {"s_libre_insecure": "Accept an invalid certificate", "s_tr_test": "Test", "s_tr_testing": "Testing…",
           "s_trservice": "Translation service", "s_tr_auto": "Automatic", "s_trkeys": "Keys…",
           "s_trkeys_title": "Translation services", "s_deepl_key": "DeepL API key (empty = disabled)",
           "s_libre_url": "LibreTranslate server address (empty = disabled)", "s_libre_key": "LibreTranslate key (optional)",
           "s_trkeys_hint": "If the preferred service fails, the others take over. The texts to translate are sent to the services you use."},
    "fr": {"s_libre_insecure": "Accepter un certificat non valide", "s_tr_test": "Tester", "s_tr_testing": "Test en cours…",
           "s_trservice": "Service de traduction", "s_tr_auto": "Automatique", "s_trkeys": "Clés…",
           "s_trkeys_title": "Services de traduction", "s_deepl_key": "Clé API DeepL (vide = désactivé)",
           "s_libre_url": "Adresse du serveur LibreTranslate (vide = désactivé)", "s_libre_key": "Clé LibreTranslate (facultative)",
           "s_trkeys_hint": "Si le service préféré échoue, les autres prennent le relais. Les textes à traduire sont envoyés aux services utilisés."},
    "es": {"s_libre_insecure": "Aceptar un certificado no válido", "s_tr_test": "Probar", "s_tr_testing": "Probando…",
           "s_trservice": "Servicio de traducción", "s_tr_auto": "Automático", "s_trkeys": "Claves…",
           "s_trkeys_title": "Servicios de traducción", "s_deepl_key": "Clave API de DeepL (vacío = desactivado)",
           "s_libre_url": "Dirección del servidor LibreTranslate (vacío = desactivado)", "s_libre_key": "Clave de LibreTranslate (opcional)",
           "s_trkeys_hint": "Si el servicio preferido falla, los demás toman el relevo. Los textos a traducir se envían a los servicios que uses."},
    "de": {"s_libre_insecure": "Ungültiges Zertifikat akzeptieren", "s_tr_test": "Testen", "s_tr_testing": "Test läuft…",
           "s_trservice": "Übersetzungsdienst", "s_tr_auto": "Automatisch", "s_trkeys": "Schlüssel…",
           "s_trkeys_title": "Übersetzungsdienste", "s_deepl_key": "DeepL-API-Schlüssel (leer = deaktiviert)",
           "s_libre_url": "LibreTranslate-Serveradresse (leer = deaktiviert)", "s_libre_key": "LibreTranslate-Schlüssel (optional)",
           "s_trkeys_hint": "Fällt der bevorzugte Dienst aus, übernehmen die anderen. Die zu übersetzenden Texte werden an die verwendeten Dienste gesendet."},
    "it": {"s_libre_insecure": "Accetta un certificato non valido", "s_tr_test": "Prova", "s_tr_testing": "Prova in corso…",
           "s_trservice": "Servizio di traduzione", "s_tr_auto": "Automatico", "s_trkeys": "Chiavi…",
           "s_trkeys_title": "Servizi di traduzione", "s_deepl_key": "Chiave API DeepL (vuoto = disattivato)",
           "s_libre_url": "Indirizzo del server LibreTranslate (vuoto = disattivato)", "s_libre_key": "Chiave LibreTranslate (facoltativa)",
           "s_trkeys_hint": "Se il servizio preferito non funziona, subentrano gli altri. I testi da tradurre vengono inviati ai servizi usati."},
    "pt": {"s_libre_insecure": "Aceitar um certificado inválido", "s_tr_test": "Testar", "s_tr_testing": "A testar…",
           "s_trservice": "Serviço de tradução", "s_tr_auto": "Automático", "s_trkeys": "Chaves…",
           "s_trkeys_title": "Serviços de tradução", "s_deepl_key": "Chave API do DeepL (vazio = desativado)",
           "s_libre_url": "Endereço do servidor LibreTranslate (vazio = desativado)", "s_libre_key": "Chave do LibreTranslate (opcional)",
           "s_trkeys_hint": "Se o serviço preferido falhar, os outros assumem. Os textos a traduzir são enviados aos serviços utilizados."},
}
for _lang, _texts in _TR_SERVICES.items():
    i18n.I18N.setdefault(_lang, {}).update(_texts)


# Right-click menu of the text fields
_EDIT_MENU = {
    "en": {"m_cut": "Cut", "m_copy": "Copy", "m_paste": "Paste", "m_select_all": "Select all"},
    "fr": {"m_cut": "Couper", "m_copy": "Copier", "m_paste": "Coller", "m_select_all": "Tout sélectionner"},
    "es": {"m_cut": "Cortar", "m_copy": "Copiar", "m_paste": "Pegar", "m_select_all": "Seleccionar todo"},
    "de": {"m_cut": "Ausschneiden", "m_copy": "Kopieren", "m_paste": "Einfügen", "m_select_all": "Alles auswählen"},
    "it": {"m_cut": "Taglia", "m_copy": "Copia", "m_paste": "Incolla", "m_select_all": "Seleziona tutto"},
    "pt": {"m_cut": "Cortar", "m_copy": "Copiar", "m_paste": "Colar", "m_select_all": "Selecionar tudo"},
}
for _lang, _texts in _EDIT_MENU.items():
    i18n.I18N.setdefault(_lang, {}).update(_texts)


# Translation by an AI model (OpenAI-compatible server)
_AI_TEXTS = {
    "en": {"s_tr_ai": "AI (LLM)", "s_ai_url": "AI service address (empty = disabled)", "s_ai_key": "AI service key", "s_ai_model": "AI model name"},
    "fr": {"s_tr_ai": "IA (LLM)", "s_ai_url": "Adresse du service IA (vide = désactivé)", "s_ai_key": "Clé du service IA", "s_ai_model": "Nom du modèle IA"},
    "es": {"s_tr_ai": "IA (LLM)", "s_ai_url": "Dirección del servicio de IA (vacío = desactivado)", "s_ai_key": "Clave del servicio de IA", "s_ai_model": "Nombre del modelo de IA"},
    "de": {"s_tr_ai": "KI (LLM)", "s_ai_url": "Adresse des KI-Dienstes (leer = deaktiviert)", "s_ai_key": "Schlüssel des KI-Dienstes", "s_ai_model": "Name des KI-Modells"},
    "it": {"s_tr_ai": "IA (LLM)", "s_ai_url": "Indirizzo del servizio IA (vuoto = disattivato)", "s_ai_key": "Chiave del servizio IA", "s_ai_model": "Nome del modello IA"},
    "pt": {"s_tr_ai": "IA (LLM)", "s_ai_url": "Endereço do serviço de IA (vazio = desativado)", "s_ai_key": "Chave do serviço de IA", "s_ai_model": "Nome do modelo de IA"},
}
for _lang, _texts in _AI_TEXTS.items():
    i18n.I18N.setdefault(_lang, {}).update(_texts)


# Button that empties the translation cache
_CACHE_TEXTS = {
    "en": {"s_cache_clear": "Clear translation cache", "s_cache_cleared": "Cache cleared ({n} texts)"},
    "fr": {"s_cache_clear": "Vider le cache de traduction", "s_cache_cleared": "Cache vidé ({n} textes)"},
    "es": {"s_cache_clear": "Vaciar la caché de traducción", "s_cache_cleared": "Caché vaciada ({n} textos)"},
    "de": {"s_cache_clear": "Übersetzungs-Cache leeren", "s_cache_cleared": "Cache geleert ({n} Texte)"},
    "it": {"s_cache_clear": "Svuota la cache delle traduzioni", "s_cache_cleared": "Cache svuotata ({n} testi)"},
    "pt": {"s_cache_clear": "Limpar a cache de traduções", "s_cache_cleared": "Cache limpa ({n} textos)"},
}
for _lang, _texts in _CACHE_TEXTS.items():
    i18n.I18N.setdefault(_lang, {}).update(_texts)


# Order of the translation services (replaces the choice of a single preferred service)
_ORDER_TEXTS = {
    "en": {"s_tr_order": "Order of the services (the first one has priority)", "s_tr_unset": "not configured", "s_trkeys": "Services and order…",
           "s_trkeys_hint": "Services are tried in this order. If one fails, the next one takes over. The texts to translate are sent to the services you use."},
    "fr": {"s_tr_order": "Ordre des services (le premier est prioritaire)", "s_tr_unset": "non configuré", "s_trkeys": "Services et ordre…",
           "s_trkeys_hint": "Les services sont essayés dans cet ordre. Si un service échoue, le suivant prend le relais. Les textes à traduire sont envoyés aux services utilisés."},
    "es": {"s_tr_order": "Orden de los servicios (el primero tiene prioridad)", "s_tr_unset": "no configurado", "s_trkeys": "Servicios y orden…",
           "s_trkeys_hint": "Los servicios se prueban en este orden. Si uno falla, el siguiente toma el relevo. Los textos a traducir se envían a los servicios que uses."},
    "de": {"s_tr_order": "Reihenfolge der Dienste (der erste hat Vorrang)", "s_tr_unset": "nicht eingerichtet", "s_trkeys": "Dienste und Reihenfolge…",
           "s_trkeys_hint": "Die Dienste werden in dieser Reihenfolge versucht. Fällt einer aus, übernimmt der nächste. Die zu übersetzenden Texte werden an die verwendeten Dienste gesendet."},
    "it": {"s_tr_order": "Ordine dei servizi (il primo ha la priorità)", "s_tr_unset": "non configurato", "s_trkeys": "Servizi e ordine…",
           "s_trkeys_hint": "I servizi vengono provati in questo ordine. Se uno non funziona, subentra il successivo. I testi da tradurre vengono inviati ai servizi usati."},
    "pt": {"s_tr_order": "Ordem dos serviços (o primeiro tem prioridade)", "s_tr_unset": "não configurado", "s_trkeys": "Serviços e ordem…",
           "s_trkeys_hint": "Os serviços são tentados por esta ordem. Se um falhar, o seguinte assume. Os textos a traduzir são enviados aos serviços utilizados."},
}
for _lang, _texts in _ORDER_TEXTS.items():
    i18n.I18N.setdefault(_lang, {}).update(_texts)


# Several AI services (the next one takes over when one fails)
_AI_LIST_TEXTS = {
    "en": {"s_ai_title": "AI service {n}", "s_ai_add": "Add another AI service"},
    "fr": {"s_ai_title": "Service IA {n}", "s_ai_add": "Ajouter un autre service IA"},
    "es": {"s_ai_title": "Servicio de IA {n}", "s_ai_add": "Añadir otro servicio de IA"},
    "de": {"s_ai_title": "KI-Dienst {n}", "s_ai_add": "Weiteren KI-Dienst hinzufügen"},
    "it": {"s_ai_title": "Servizio IA {n}", "s_ai_add": "Aggiungi un altro servizio IA"},
    "pt": {"s_ai_title": "Serviço de IA {n}", "s_ai_add": "Adicionar outro serviço de IA"},
}
for _lang, _texts in _AI_LIST_TEXTS.items():
    i18n.I18N.setdefault(_lang, {}).update(_texts)


# Button that folds / unfolds the profile and game cards
_FOLD_TEXTS = {
    "en": {"tip_head": "Hide / Show the profile and game cards"},
    "fr": {"tip_head": "Masquer / Afficher les cartes profil et jeu"},
    "es": {"tip_head": "Ocultar / Mostrar las tarjetas de perfil y juego"},
    "de": {"tip_head": "Profil- und Spielkarten ausblenden / einblenden"},
    "it": {"tip_head": "Nascondi / Mostra le schede profilo e gioco"},
    "pt": {"tip_head": "Ocultar / Mostrar os cartões de perfil e jogo"},
}
for _lang, _texts in _FOLD_TEXTS.items():
    i18n.I18N.setdefault(_lang, {}).update(_texts)


# Always on top: message when the window manager (Linux) does not support it
_TOP_TEXTS = {
    "en": {"ontop_unsupported": "Always on top not supported"},
    "fr": {"ontop_unsupported": "Premier plan non pris en charge"},
    "es": {"ontop_unsupported": "Primer plano no compatible"},
    "de": {"ontop_unsupported": "Vordergrund nicht unterstützt"},
    "it": {"ontop_unsupported": "Primo piano non supportato"},
    "pt": {"ontop_unsupported": "Primeiro plano não suportado"},
}
for _lang, _texts in _TOP_TEXTS.items():
    i18n.I18N.setdefault(_lang, {}).update(_texts)


# OBS overlay (settings)
_OVERLAY_KEYS = ["s_overlay", "ov_copy", "ov_copied", "ov_hint", "ov_error", "ov_last", "ov_port_bad", "s_overlay_glass"]
_OVERLAY = {
    "en": ["OBS overlay (streaming)", "Copy the address", "Address copied ✓", "In OBS, add a \"Browser\" source (460 × 240):",
           "The OBS overlay cannot start: port {p} is already used.", "Latest achievement",
           "The port of the OBS overlay must be a number from 1024 to 65535.", "Bubble overlay"],
    "fr": ["Overlay OBS (streaming)", "Copier l'adresse", "Adresse copiée ✓", "Dans OBS, ajoutez une source « Navigateur » (460 × 240) :",
           "L'overlay OBS ne peut pas démarrer : le port {p} est déjà utilisé.", "Dernier succès débloqué",
           "Le port de l'overlay OBS doit être un nombre de 1024 à 65535.", "Overlay en bulles"],
    "es": ["Overlay OBS (streaming)", "Copiar la dirección", "Dirección copiada ✓", "En OBS, añade una fuente «Navegador» (460 × 240):",
           "El overlay OBS no puede iniciarse: el puerto {p} ya está en uso.", "Último logro desbloqueado",
           "El puerto del overlay OBS debe ser un número entre 1024 y 65535.", "Overlay en burbujas"],
    "de": ["OBS-Overlay (Streaming)", "Adresse kopieren", "Adresse kopiert ✓", "In OBS eine „Browser“-Quelle hinzufügen (460 × 240):",
           "Das OBS-Overlay kann nicht starten: Port {p} wird bereits verwendet.", "Zuletzt freigeschaltet",
           "Der Port des OBS-Overlays muss eine Zahl von 1024 bis 65535 sein.", "Overlay als Blasen"],
    "it": ["Overlay OBS (streaming)", "Copia l'indirizzo", "Indirizzo copiato ✓", "In OBS, aggiungi una sorgente «Browser» (460 × 240):",
           "L'overlay OBS non può avviarsi: la porta {p} è già in uso.", "Ultimo obiettivo sbloccato",
           "La porta dell'overlay OBS deve essere un numero da 1024 a 65535.", "Overlay a bolle"],
    "pt": ["Overlay OBS (streaming)", "Copiar o endereço", "Endereço copiado ✓", "No OBS, adicione uma fonte «Navegador» (460 × 240):",
           "O overlay OBS não pode iniciar: a porta {p} já está a ser usada.", "Última conquista desbloqueada",
           "A porta do overlay OBS deve ser um número de 1024 a 65535.", "Overlay em bolhas"],
}
for _lang, _values in _OVERLAY.items():
    i18n.I18N.setdefault(_lang, {}).update(zip(_OVERLAY_KEYS, _values))


# Clickable pictures (profile, game, achievement): tooltip
for _lang, _text in (("en", "Open on RetroAchievements"), ("fr", "Ouvrir sur RetroAchievements"),
                     ("es", "Abrir en RetroAchievements"), ("de", "Auf RetroAchievements öffnen"),
                     ("it", "Apri su RetroAchievements"), ("pt", "Abrir no RetroAchievements")):
    i18n.I18N.setdefault(_lang, {})["tip_ra"] = _text


def friendly_error(e):
    """Short, readable message (in the current language) for a network / API error."""
    if isinstance(e, urllib.error.HTTPError):
        if e.code in (401, 403):
            return i18n.T("err_key")
        if e.code == 429:
            return i18n.T("err_rate")
        return i18n.T("err_server", c=e.code)
    if isinstance(e, (urllib.error.URLError, TimeoutError, OSError)):
        return i18n.T("err_net")
    return str(e)[:80] or e.__class__.__name__
