"""Strings of the hotkey overlay (Settings > Overlay and the overlay window itself).

Kept apart from i18n.py: importing this module merges the tables into the shared ones, so `tr("ov_...")`
works everywhere. Every language carries the same keys and the same {placeholders}.
"""
from __future__ import annotations

STRINGS: dict[str, dict[str, str]] = {
    "en": {
        "ov_menu": "Overlay",
        "ov_enable": "Show the overlay with a hotkey",
        "ov_enable_tip": "Press the shortcut to see the battery of every device for a few seconds, "
                         "even over a game. It does not appear over games in exclusive fullscreen mode "
                         "(use windowed or borderless).",
        "ov_shortcut": "Shortcut",
        "ov_seconds": "Show for",
        "ov_seconds_value": "{n} s",
        "ov_corner": "Corner",
        "ov_corner_top-left": "Top left",
        "ov_corner_top-right": "Top right",
        "ov_corner_bottom-left": "Bottom left",
        "ov_corner_bottom-right": "Bottom right",
        "ov_in_use": "This shortcut is in use by another app",
        "ov_fullscreen_note": "Not shown over exclusive fullscreen games",
        "ov_no_devices": "No devices to show",
    },
    "es": {
        "ov_menu": "Superposición",
        "ov_enable": "Mostrar la superposición con un atajo",
        "ov_enable_tip": "Pulsa el atajo para ver la batería de todos los dispositivos unos segundos, "
                         "incluso sobre un juego. No aparece sobre juegos en pantalla completa exclusiva "
                         "(usa modo ventana o sin bordes).",
        "ov_shortcut": "Atajo",
        "ov_seconds": "Mostrar durante",
        "ov_seconds_value": "{n} s",
        "ov_corner": "Esquina",
        "ov_corner_top-left": "Arriba a la izquierda",
        "ov_corner_top-right": "Arriba a la derecha",
        "ov_corner_bottom-left": "Abajo a la izquierda",
        "ov_corner_bottom-right": "Abajo a la derecha",
        "ov_in_use": "Este atajo lo usa otra aplicación",
        "ov_fullscreen_note": "No se ve sobre juegos en pantalla completa exclusiva",
        "ov_no_devices": "No hay dispositivos que mostrar",
    },
    "pt": {
        "ov_menu": "Sobreposição",
        "ov_enable": "Mostrar a sobreposição com um atalho",
        "ov_enable_tip": "Pressione o atalho para ver a bateria de todos os dispositivos por alguns segundos, "
                         "mesmo sobre um jogo. Não aparece sobre jogos em tela cheia exclusiva "
                         "(use modo janela ou sem bordas).",
        "ov_shortcut": "Atalho",
        "ov_seconds": "Mostrar por",
        "ov_seconds_value": "{n} s",
        "ov_corner": "Canto",
        "ov_corner_top-left": "Superior esquerdo",
        "ov_corner_top-right": "Superior direito",
        "ov_corner_bottom-left": "Inferior esquerdo",
        "ov_corner_bottom-right": "Inferior direito",
        "ov_in_use": "Este atalho está em uso por outro aplicativo",
        "ov_fullscreen_note": "Não aparece sobre jogos em tela cheia exclusiva",
        "ov_no_devices": "Nenhum dispositivo para mostrar",
    },
    "fr": {
        "ov_menu": "Surimpression",
        "ov_enable": "Afficher la surimpression avec un raccourci",
        "ov_enable_tip": "Appuyez sur le raccourci pour voir la batterie de chaque appareil pendant quelques "
                         "secondes, même par-dessus un jeu. Elle n'apparaît pas sur les jeux en plein écran "
                         "exclusif (utilisez le mode fenêtré ou sans bordure).",
        "ov_shortcut": "Raccourci",
        "ov_seconds": "Afficher pendant",
        "ov_seconds_value": "{n} s",
        "ov_corner": "Coin",
        "ov_corner_top-left": "En haut à gauche",
        "ov_corner_top-right": "En haut à droite",
        "ov_corner_bottom-left": "En bas à gauche",
        "ov_corner_bottom-right": "En bas à droite",
        "ov_in_use": "Ce raccourci est utilisé par une autre application",
        "ov_fullscreen_note": "Invisible sur les jeux en plein écran exclusif",
        "ov_no_devices": "Aucun appareil à afficher",
    },
    "ru": {
        "ov_menu": "Оверлей",
        "ov_enable": "Показывать оверлей по горячей клавише",
        "ov_enable_tip": "Нажмите сочетание, чтобы на несколько секунд увидеть заряд всех устройств, "
                         "даже поверх игры. Поверх игр в эксклюзивном полноэкранном режиме он не "
                         "отображается (используйте оконный режим или режим без рамки).",
        "ov_shortcut": "Сочетание клавиш",
        "ov_seconds": "Показывать",
        "ov_seconds_value": "{n} с",
        "ov_corner": "Угол",
        "ov_corner_top-left": "Вверху слева",
        "ov_corner_top-right": "Вверху справа",
        "ov_corner_bottom-left": "Внизу слева",
        "ov_corner_bottom-right": "Внизу справа",
        "ov_in_use": "Это сочетание уже занято другим приложением",
        "ov_fullscreen_note": "Не отображается поверх игр в эксклюзивном полноэкранном режиме",
        "ov_no_devices": "Нет устройств для показа",
    },
    "zh": {
        "ov_menu": "悬浮层",
        "ov_enable": "使用快捷键显示悬浮层",
        "ov_enable_tip": "按下快捷键即可在几秒内查看所有设备的电量，即使在游戏之上也可以。"
                         "独占全屏的游戏中不会显示（请使用窗口或无边框模式）。",
        "ov_shortcut": "快捷键",
        "ov_seconds": "显示时长",
        "ov_seconds_value": "{n} 秒",
        "ov_corner": "角落",
        "ov_corner_top-left": "左上角",
        "ov_corner_top-right": "右上角",
        "ov_corner_bottom-left": "左下角",
        "ov_corner_bottom-right": "右下角",
        "ov_in_use": "此快捷键已被其他应用占用",
        "ov_fullscreen_note": "在独占全屏游戏中不会显示",
        "ov_no_devices": "没有可显示的设备",
    },
    "ja": {
        "ov_menu": "オーバーレイ",
        "ov_enable": "ホットキーでオーバーレイを表示",
        "ov_enable_tip": "ショートカットを押すと、ゲームの上でも数秒間すべてのデバイスのバッテリー残量を"
                         "確認できます。排他的フルスクリーンのゲームでは表示されません"
                         "（ウィンドウまたはボーダーレスを使用してください）。",
        "ov_shortcut": "ショートカット",
        "ov_seconds": "表示時間",
        "ov_seconds_value": "{n} 秒",
        "ov_corner": "表示位置",
        "ov_corner_top-left": "左上",
        "ov_corner_top-right": "右上",
        "ov_corner_bottom-left": "左下",
        "ov_corner_bottom-right": "右下",
        "ov_in_use": "このショートカットは別のアプリで使用中です",
        "ov_fullscreen_note": "排他的フルスクリーンのゲームでは表示されません",
        "ov_no_devices": "表示するデバイスがありません",
    },
}


def install() -> None:
    """Merge the overlay strings into the shared language tables (idempotent)."""
    from . import i18n
    for lang, table in STRINGS.items():
        i18n._TABLES[lang].update(table)


install()
