"""UI strings of Settings > Integrations (status.json, local API). Registered into the i18n tables on import."""
from __future__ import annotations

STRINGS = {
    "en": {
        "int_menu": "Integrations",
        "int_status_json": "Write status.json",
        "int_status_json_tip": "Saves the battery levels shown in the taskbar to a file other programs can read "
                               "(Rainmeter, scripts). No addresses or serial numbers.",
        "int_local_api": "Local API (this PC only)",
        "int_local_api_tip": "Serves the same data at http://127.0.0.1 for tools such as Home Assistant. "
                             "Only programs on this PC can connect.",
        "int_api_port": "API port",
        "int_copy_url": "Copy API URL",
        "int_open_folder": "Open status.json folder",
        "int_port_busy": "Port {port} is already in use. Choose another port.",
        "int_copied": "API URL copied",
    },
    "es": {
        "int_menu": "Integraciones",
        "int_status_json": "Escribir status.json",
        "int_status_json_tip": "Guarda los niveles de batería de la barra de tareas en un archivo que otros programas "
                               "pueden leer (Rainmeter, scripts). Sin direcciones ni números de serie.",
        "int_local_api": "API local (solo este PC)",
        "int_local_api_tip": "Ofrece los mismos datos en http://127.0.0.1 para herramientas como Home Assistant. "
                             "Solo pueden conectarse programas de este PC.",
        "int_api_port": "Puerto de la API",
        "int_copy_url": "Copiar URL de la API",
        "int_open_folder": "Abrir carpeta de status.json",
        "int_port_busy": "El puerto {port} ya está en uso. Elige otro puerto.",
        "int_copied": "URL de la API copiada",
    },
    "pt": {
        "int_menu": "Integrações",
        "int_status_json": "Gravar status.json",
        "int_status_json_tip": "Guarda os níveis de bateria da barra de tarefas num ficheiro que outros programas "
                               "podem ler (Rainmeter, scripts). Sem endereços nem números de série.",
        "int_local_api": "API local (só este PC)",
        "int_local_api_tip": "Disponibiliza os mesmos dados em http://127.0.0.1 para ferramentas como o Home Assistant. "
                             "Só programas deste PC se podem ligar.",
        "int_api_port": "Porta da API",
        "int_copy_url": "Copiar URL da API",
        "int_open_folder": "Abrir pasta do status.json",
        "int_port_busy": "A porta {port} já está em uso. Escolha outra porta.",
        "int_copied": "URL da API copiado",
    },
    "fr": {
        "int_menu": "Intégrations",
        "int_status_json": "Écrire status.json",
        "int_status_json_tip": "Enregistre les niveaux de batterie de la barre des tâches dans un fichier lisible par "
                               "d'autres programmes (Rainmeter, scripts). Aucune adresse ni numéro de série.",
        "int_local_api": "API locale (ce PC uniquement)",
        "int_local_api_tip": "Fournit les mêmes données sur http://127.0.0.1 pour des outils comme Home Assistant. "
                             "Seuls les programmes de ce PC peuvent s'y connecter.",
        "int_api_port": "Port de l'API",
        "int_copy_url": "Copier l'URL de l'API",
        "int_open_folder": "Ouvrir le dossier de status.json",
        "int_port_busy": "Le port {port} est déjà utilisé. Choisissez un autre port.",
        "int_copied": "URL de l'API copiée",
    },
    "ru": {
        "int_menu": "Интеграции",
        "int_status_json": "Записывать status.json",
        "int_status_json_tip": "Сохраняет уровни заряда с панели задач в файл, который могут читать другие программы "
                               "(Rainmeter, скрипты). Без адресов и серийных номеров.",
        "int_local_api": "Локальный API (только этот ПК)",
        "int_local_api_tip": "Отдаёт те же данные по адресу http://127.0.0.1 для таких инструментов, как Home Assistant. "
                             "Подключиться могут только программы на этом ПК.",
        "int_api_port": "Порт API",
        "int_copy_url": "Копировать URL API",
        "int_open_folder": "Открыть папку status.json",
        "int_port_busy": "Порт {port} уже занят. Выберите другой порт.",
        "int_copied": "URL API скопирован",
    },
    "zh": {
        "int_menu": "集成",
        "int_status_json": "写入 status.json",
        "int_status_json_tip": "将任务栏中显示的电量保存到其他程序可读取的文件中（Rainmeter、脚本）。不含地址或序列号。",
        "int_local_api": "本地 API（仅限本机）",
        "int_local_api_tip": "在 http://127.0.0.1 提供相同的数据，供 Home Assistant 等工具使用。只有本机上的程序可以连接。",
        "int_api_port": "API 端口",
        "int_copy_url": "复制 API 地址",
        "int_open_folder": "打开 status.json 所在文件夹",
        "int_port_busy": "端口 {port} 已被占用，请选择其他端口。",
        "int_copied": "已复制 API 地址",
    },
    "ja": {
        "int_menu": "連携",
        "int_status_json": "status.json を書き出す",
        "int_status_json_tip": "タスクバーに表示しているバッテリー残量を、他のプログラム（Rainmeter やスクリプト）が"
                               "読めるファイルに保存します。アドレスやシリアル番号は含まれません。",
        "int_local_api": "ローカル API（この PC のみ）",
        "int_local_api_tip": "同じデータを http://127.0.0.1 で提供し、Home Assistant などから利用できます。"
                             "接続できるのはこの PC 上のプログラムだけです。",
        "int_api_port": "API ポート",
        "int_copy_url": "API の URL をコピー",
        "int_open_folder": "status.json のフォルダーを開く",
        "int_port_busy": "ポート {port} は既に使用されています。別のポートを選んでください。",
        "int_copied": "API の URL をコピーしました",
    },
}


def register() -> None:
    """Merge STRINGS into the i18n tables (idempotent)."""
    from . import i18n
    for lang, table in STRINGS.items():
        i18n._TABLES[lang].update(table)


register()
