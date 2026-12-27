"""Strings of the device report window (Settings > Create device report).

STRINGS = {lang: {key: text}}; merged into the main tables by i18n._merge_feature_strings.
Every language carries the same keys and the same {placeholders}.
"""
from __future__ import annotations

STRINGS: dict[str, dict[str, str]] = {
    "en": {
        "rep_menu": "Create device report…",
        "rep_title": "Device report",
        "rep_intro": "Creates a text file to attach to an issue when a device is missing or shows a wrong "
                     "value. It lists the connected devices and how the app reads them, without MAC "
                     "addresses, serial numbers or your user name. You see the text before saving it and "
                     "nothing is sent.",
        "rep_listen": "Also listen to the devices for {n} seconds",
        "rep_listen_tip": "Only receives what the devices send on their manufacturer channels; keyboards and "
                          "mice are never listened to. Use the device normally, but do not type anything "
                          "private meanwhile.",
        "rep_create": "Create report",
        "rep_cancel": "Cancel",
        "rep_working": "Collecting information…",
        "rep_listening": "Listening to the devices ({n} seconds)…",
        "rep_ready": "Report ready. Read it and delete anything you do not want to share.",
        "rep_cancelled": "Report cancelled.",
        "rep_failed": "The report could not be created.",
        "rep_preview": "Report text",
        "rep_copy": "Copy",
        "rep_copied": "Copied to the clipboard.",
        "rep_save": "Save…",
        "rep_filter": "Text files",
        "rep_saved": "Saved as {name}.",
        "rep_save_failed": "The file could not be saved.",
        "rep_issue": "Open the report form on GitHub",
        "rep_close": "Close",
    },
    "es": {
        "rep_menu": "Informe de dispositivo…",
        "rep_title": "Informe de dispositivo",
        "rep_intro": "Crea un archivo de texto para adjuntar a una incidencia cuando falta un dispositivo o "
                     "muestra un valor erróneo. Recoge los dispositivos conectados y cómo los lee la "
                     "aplicación, sin direcciones MAC, números de serie ni tu nombre de usuario. Ves el "
                     "texto antes de guardarlo y no se envía nada.",
        "rep_listen": "Escuchar también los dispositivos durante {n} segundos",
        "rep_listen_tip": "Solo recibe lo que los dispositivos envían por sus canales de fabricante; nunca "
                          "se escuchan teclados ni ratones. Usa el dispositivo con normalidad, pero no "
                          "escribas nada privado mientras tanto.",
        "rep_create": "Crear informe",
        "rep_cancel": "Cancelar",
        "rep_working": "Recopilando información…",
        "rep_listening": "Escuchando los dispositivos ({n} segundos)…",
        "rep_ready": "Informe listo. Léelo y borra lo que no quieras compartir.",
        "rep_cancelled": "Informe cancelado.",
        "rep_failed": "No se pudo crear el informe.",
        "rep_preview": "Texto del informe",
        "rep_copy": "Copiar",
        "rep_copied": "Copiado al portapapeles.",
        "rep_save": "Guardar…",
        "rep_filter": "Archivos de texto",
        "rep_saved": "Guardado como {name}.",
        "rep_save_failed": "No se pudo guardar el archivo.",
        "rep_issue": "Abrir el formulario de informe en GitHub",
        "rep_close": "Cerrar",
    },
    "pt": {
        "rep_menu": "Relatório de dispositivo…",
        "rep_title": "Relatório de dispositivo",
        "rep_intro": "Cria um arquivo de texto para anexar a uma issue quando um dispositivo não aparece ou "
                     "mostra um valor errado. Ele lista os dispositivos conectados e como o aplicativo os "
                     "lê, sem endereços MAC, números de série nem seu nome de usuário. Você vê o texto antes "
                     "de salvá-lo e nada é enviado.",
        "rep_listen": "Também escutar os dispositivos por {n} segundos",
        "rep_listen_tip": "Apenas recebe o que os dispositivos enviam pelos canais do fabricante; teclados e "
                          "mouses nunca são escutados. Use o dispositivo normalmente, mas não digite nada "
                          "privado enquanto isso.",
        "rep_create": "Criar relatório",
        "rep_cancel": "Cancelar",
        "rep_working": "Coletando informações…",
        "rep_listening": "Escutando os dispositivos ({n} segundos)…",
        "rep_ready": "Relatório pronto. Leia-o e apague o que não quiser compartilhar.",
        "rep_cancelled": "Relatório cancelado.",
        "rep_failed": "Não foi possível criar o relatório.",
        "rep_preview": "Texto do relatório",
        "rep_copy": "Copiar",
        "rep_copied": "Copiado para a área de transferência.",
        "rep_save": "Salvar…",
        "rep_filter": "Arquivos de texto",
        "rep_saved": "Salvo como {name}.",
        "rep_save_failed": "Não foi possível salvar o arquivo.",
        "rep_issue": "Abrir o formulário de relato no GitHub",
        "rep_close": "Fechar",
    },
    "fr": {
        "rep_menu": "Rapport d’appareil…",
        "rep_title": "Rapport d’appareil",
        "rep_intro": "Crée un fichier texte à joindre à un ticket lorsqu’un appareil manque ou affiche une "
                     "valeur erronée. Il liste les appareils connectés et la façon dont l’application les "
                     "lit, sans adresses MAC, numéros de série ni votre nom d’utilisateur. Vous voyez le "
                     "texte avant de l’enregistrer et rien n’est envoyé.",
        "rep_listen": "Écouter aussi les appareils pendant {n} secondes",
        "rep_listen_tip": "Reçoit uniquement ce que les appareils envoient sur leurs canaux fabricant ; les "
                          "claviers et les souris ne sont jamais écoutés. Utilisez l’appareil normalement, "
                          "mais ne saisissez rien de privé pendant ce temps.",
        "rep_create": "Créer le rapport",
        "rep_cancel": "Annuler",
        "rep_working": "Collecte des informations…",
        "rep_listening": "Écoute des appareils ({n} secondes)…",
        "rep_ready": "Rapport prêt. Lisez-le et supprimez ce que vous ne voulez pas partager.",
        "rep_cancelled": "Rapport annulé.",
        "rep_failed": "Impossible de créer le rapport.",
        "rep_preview": "Texte du rapport",
        "rep_copy": "Copier",
        "rep_copied": "Copié dans le presse-papiers.",
        "rep_save": "Enregistrer…",
        "rep_filter": "Fichiers texte",
        "rep_saved": "Enregistré sous {name}.",
        "rep_save_failed": "Impossible d’enregistrer le fichier.",
        "rep_issue": "Ouvrir le formulaire de signalement sur GitHub",
        "rep_close": "Fermer",
    },
    "ru": {
        "rep_menu": "Отчёт об устройстве…",
        "rep_title": "Отчёт об устройстве",
        "rep_intro": "Создаёт текстовый файл, который можно приложить к обращению (issue), если устройство "
                     "не отображается или показывает неверное значение. В нём перечислены подключённые "
                     "устройства и то, как приложение их считывает, без MAC-адресов, серийных номеров и "
                     "вашего имени пользователя. Вы увидите текст до сохранения, и ничего не отправляется.",
        "rep_listen": "Также прослушивать устройства {n} с",
        "rep_listen_tip": "Только принимает то, что устройства отправляют по каналам производителя; "
                          "клавиатуры и мыши никогда не прослушиваются. Пользуйтесь устройством как обычно, "
                          "но не набирайте в это время ничего личного.",
        "rep_create": "Создать отчёт",
        "rep_cancel": "Отмена",
        "rep_working": "Сбор информации…",
        "rep_listening": "Прослушивание устройств ({n} с)…",
        "rep_ready": "Отчёт готов. Прочитайте его и удалите всё, чем не хотите делиться.",
        "rep_cancelled": "Создание отчёта отменено.",
        "rep_failed": "Не удалось создать отчёт.",
        "rep_preview": "Текст отчёта",
        "rep_copy": "Копировать",
        "rep_copied": "Скопировано в буфер обмена.",
        "rep_save": "Сохранить…",
        "rep_filter": "Текстовые файлы",
        "rep_saved": "Сохранено как {name}.",
        "rep_save_failed": "Не удалось сохранить файл.",
        "rep_issue": "Открыть форму отчёта на GitHub",
        "rep_close": "Закрыть",
    },
    "zh": {
        "rep_menu": "生成设备报告…",
        "rep_title": "设备报告",
        "rep_intro": "当某个设备未显示或数值错误时，生成一个可附加到 issue 的文本文件。它列出已连接的"
                     "设备以及应用读取它们的方式，不包含 MAC 地址、序列号或您的用户名。保存前您可以查看"
                     "全文，且不会发送任何内容。",
        "rep_listen": "同时监听设备 {n} 秒",
        "rep_listen_tip": "仅接收设备通过厂商通道发送的数据；从不监听键盘和鼠标。请照常使用设备，但在此期间不要输入任何隐私内容。",
        "rep_create": "生成报告",
        "rep_cancel": "取消",
        "rep_working": "正在收集信息…",
        "rep_listening": "正在监听设备（{n} 秒）…",
        "rep_ready": "报告已就绪。请阅读并删除您不想分享的内容。",
        "rep_cancelled": "已取消生成报告。",
        "rep_failed": "无法生成报告。",
        "rep_preview": "报告内容",
        "rep_copy": "复制",
        "rep_copied": "已复制到剪贴板。",
        "rep_save": "保存…",
        "rep_filter": "文本文件",
        "rep_saved": "已保存为 {name}。",
        "rep_save_failed": "无法保存文件。",
        "rep_issue": "在 GitHub 上打开报告表单",
        "rep_close": "关闭",
    },
    "ja": {
        "rep_menu": "デバイスレポートを作成…",
        "rep_title": "デバイスレポート",
        "rep_intro": "デバイスが表示されない、または値が正しくない場合に、issue に添付するテキストファ"
                     "イルを作成します。接続中のデバイスと、アプリによる読み取り方法を一覧にします。MAC "
                     "アドレス、シリアル番号、ユーザー名は含まれません。保存する前に内容を確認でき、何も送信"
                     "されません。",
        "rep_listen": "デバイスからの受信も {n} 秒間行う",
        "rep_listen_tip": "デバイスがメーカー独自のチャンネルで送る内容を受信するだけです。キーボードとマウス"
                          "は受信の対象外です。デバイスは普段どおり使ってかまいませんが、その間は個人的な内容"
                          "を入力しないでください。",
        "rep_create": "レポートを作成",
        "rep_cancel": "キャンセル",
        "rep_working": "情報を収集しています…",
        "rep_listening": "デバイスから受信しています（{n} 秒）…",
        "rep_ready": "レポートができました。内容を読み、共有したくない部分は削除してください。",
        "rep_cancelled": "レポートの作成をキャンセルしました。",
        "rep_failed": "レポートを作成できませんでした。",
        "rep_preview": "レポートの本文",
        "rep_copy": "コピー",
        "rep_copied": "クリップボードにコピーしました。",
        "rep_save": "保存…",
        "rep_filter": "テキストファイル",
        "rep_saved": "{name} として保存しました。",
        "rep_save_failed": "ファイルを保存できませんでした。",
        "rep_issue": "GitHub の報告フォームを開く",
        "rep_close": "閉じる",
    },
    "de": {
        "rep_menu": "Gerätebericht erstellen…",
        "rep_title": "Gerätebericht",
        "rep_intro": "Erstellt eine Textdatei zum Anhängen an ein Issue, wenn ein Gerät fehlt oder einen "
                     "falschen Wert anzeigt. Sie listet die verbundenen Geräte auf und wie die App sie "
                     "ausliest, ohne MAC-Adressen, Seriennummern oder deinen Benutzernamen. Du siehst den "
                     "Text vor dem Speichern und nichts wird gesendet.",
        "rep_listen": "Zusätzlich {n} Sekunden lang auf die Geräte hören",
        "rep_listen_tip": "Empfängt nur, was die Geräte über ihre Herstellerkanäle senden; Tastaturen und "
                          "Mäuse werden nie abgehört. Nutze das Gerät wie gewohnt, aber tippe währenddessen "
                          "nichts Privates.",
        "rep_create": "Bericht erstellen",
        "rep_cancel": "Abbrechen",
        "rep_working": "Informationen werden gesammelt…",
        "rep_listening": "Geräte werden abgehört ({n} Sekunden)…",
        "rep_ready": "Bericht fertig. Lies ihn und lösche alles, was du nicht teilen möchtest.",
        "rep_cancelled": "Bericht abgebrochen.",
        "rep_failed": "Der Bericht konnte nicht erstellt werden.",
        "rep_preview": "Berichtstext",
        "rep_copy": "Kopieren",
        "rep_copied": "In die Zwischenablage kopiert.",
        "rep_save": "Speichern…",
        "rep_filter": "Textdateien",
        "rep_saved": "Als {name} gespeichert.",
        "rep_save_failed": "Die Datei konnte nicht gespeichert werden.",
        "rep_issue": "Meldeformular auf GitHub öffnen",
        "rep_close": "Schließen",
    },
    "it": {
        "rep_menu": "Report del dispositivo…",
        "rep_title": "Report del dispositivo",
        "rep_intro": "Crea un file di testo da allegare a una issue quando un dispositivo non compare o "
                     "mostra un valore errato. Elenca i dispositivi collegati e come l’app li legge, senza "
                     "indirizzi MAC, numeri di serie né il tuo nome utente. Vedi il testo prima di salvarlo "
                     "e non viene inviato nulla.",
        "rep_listen": "Ascolta anche i dispositivi per {n} secondi",
        "rep_listen_tip": "Riceve solo ciò che i dispositivi inviano sui canali del produttore; tastiere e "
                          "mouse non vengono mai ascoltati. Usa il dispositivo normalmente, ma nel frattempo "
                          "non digitare nulla di privato.",
        "rep_create": "Crea report",
        "rep_cancel": "Annulla",
        "rep_working": "Raccolta delle informazioni…",
        "rep_listening": "Ascolto dei dispositivi ({n} secondi)…",
        "rep_ready": "Report pronto. Leggilo ed elimina ciò che non vuoi condividere.",
        "rep_cancelled": "Report annullato.",
        "rep_failed": "Impossibile creare il report.",
        "rep_preview": "Testo del report",
        "rep_copy": "Copia",
        "rep_copied": "Copiato negli appunti.",
        "rep_save": "Salva…",
        "rep_filter": "File di testo",
        "rep_saved": "Salvato come {name}.",
        "rep_save_failed": "Impossibile salvare il file.",
        "rep_issue": "Apri il modulo di segnalazione su GitHub",
        "rep_close": "Chiudi",
    },
    "ko": {
        "rep_menu": "장치 보고서 만들기…",
        "rep_title": "장치 보고서",
        "rep_intro": "장치가 표시되지 않거나 잘못된 값이 표시될 때 이슈에 첨부할 텍스트 파일을 만듭니다. 연결된 장치와 앱이 장치를 읽는 방식을 나열하며, MAC 주소, 일련 "
                     "번호, 사용자 이름은 포함하지 않습니다. 저장하기 전에 내용을 볼 수 있으며 아무것도 전송되지 않습니다.",
        "rep_listen": "{n}초 동안 장치 신호도 수신",
        "rep_listen_tip": "장치가 제조사 채널로 보내는 내용만 받으며, 키보드와 마우스는 절대 수신하지 않습니다. 장치는 평소처럼 사용하되, 그동안 개인적인 내용은 입력하지 "
                          "마세요.",
        "rep_create": "보고서 만들기",
        "rep_cancel": "취소",
        "rep_working": "정보를 수집하는 중…",
        "rep_listening": "장치 신호를 수신하는 중 ({n}초)…",
        "rep_ready": "보고서가 준비되었습니다. 읽어 보고 공유하고 싶지 않은 내용은 삭제하세요.",
        "rep_cancelled": "보고서 만들기를 취소했습니다.",
        "rep_failed": "보고서를 만들 수 없습니다.",
        "rep_preview": "보고서 내용",
        "rep_copy": "복사",
        "rep_copied": "클립보드에 복사했습니다.",
        "rep_save": "저장…",
        "rep_filter": "텍스트 파일",
        "rep_saved": "{name}(으)로 저장했습니다.",
        "rep_save_failed": "파일을 저장할 수 없습니다.",
        "rep_issue": "GitHub에서 제보 양식 열기",
        "rep_close": "닫기",
    },
    "pl": {
        "rep_menu": "Raport o urządzeniu…",
        "rep_title": "Raport o urządzeniu",
        "rep_intro": "Tworzy plik tekstowy do dołączenia do zgłoszenia (issue), gdy brakuje urządzenia lub "
                     "pokazuje ono błędną wartość. Zawiera listę podłączonych urządzeń i sposób, w jaki "
                     "aplikacja je odczytuje, bez adresów MAC, numerów seryjnych i nazwy użytkownika. "
                     "Widzisz tekst przed zapisaniem i nic nie jest wysyłane.",
        "rep_listen": "Także nasłuchuj urządzeń przez {n} s",
        "rep_listen_tip": "Odbiera tylko to, co urządzenia wysyłają kanałami producenta; klawiatury i myszy "
                          "nigdy nie są nasłuchiwane. Korzystaj z urządzenia normalnie, ale w tym czasie nie "
                          "wpisuj niczego prywatnego.",
        "rep_create": "Utwórz raport",
        "rep_cancel": "Anuluj",
        "rep_working": "Zbieranie informacji…",
        "rep_listening": "Nasłuchiwanie urządzeń ({n} s)…",
        "rep_ready": "Raport gotowy. Przeczytaj go i usuń to, czego nie chcesz udostępniać.",
        "rep_cancelled": "Anulowano tworzenie raportu.",
        "rep_failed": "Nie można utworzyć raportu.",
        "rep_preview": "Treść raportu",
        "rep_copy": "Kopiuj",
        "rep_copied": "Skopiowano do schowka.",
        "rep_save": "Zapisz…",
        "rep_filter": "Pliki tekstowe",
        "rep_saved": "Zapisano jako {name}.",
        "rep_save_failed": "Nie można zapisać pliku.",
        "rep_issue": "Otwórz formularz zgłoszenia w serwisie GitHub",
        "rep_close": "Zamknij",
    },
    "tr": {
        "rep_menu": "Cihaz raporu oluştur…",
        "rep_title": "Cihaz raporu",
        "rep_intro": "Bir cihaz görünmediğinde veya yanlış bir değer gösterdiğinde bir issue'ya eklemek "
                     "üzere bir metin dosyası oluşturur. Bağlı cihazları ve uygulamanın onları nasıl "
                     "okuduğunu listeler; MAC adresleri, seri numaraları veya kullanıcı adınız yer almaz. "
                     "Metni kaydetmeden önce görürsünüz ve hiçbir şey gönderilmez.",
        "rep_listen": "Cihazları ayrıca {n} saniye dinle",
        "rep_listen_tip": "Yalnızca cihazların üretici kanallarından gönderdiklerini alır; klavyeler ve "
                          "fareler asla dinlenmez. Cihazı normal şekilde kullanın, ancak bu sırada özel "
                          "hiçbir şey yazmayın.",
        "rep_create": "Rapor oluştur",
        "rep_cancel": "İptal",
        "rep_working": "Bilgiler toplanıyor…",
        "rep_listening": "Cihazlar dinleniyor ({n} saniye)…",
        "rep_ready": "Rapor hazır. Okuyun ve paylaşmak istemediğiniz her şeyi silin.",
        "rep_cancelled": "Rapor iptal edildi.",
        "rep_failed": "Rapor oluşturulamadı.",
        "rep_preview": "Rapor metni",
        "rep_copy": "Kopyala",
        "rep_copied": "Panoya kopyalandı.",
        "rep_save": "Kaydet…",
        "rep_filter": "Metin dosyaları",
        "rep_saved": "{name} olarak kaydedildi.",
        "rep_save_failed": "Dosya kaydedilemedi.",
        "rep_issue": "GitHub'da bildirim formunu aç",
        "rep_close": "Kapat",
    },
    "uk": {
        "rep_menu": "Звіт про пристрій…",
        "rep_title": "Звіт про пристрій",
        "rep_intro": "Створює текстовий файл, який можна додати до звернення (issue), якщо пристрій не "
                     "відображається або показує хибне значення. У ньому перелічено підключені пристрої та "
                     "те, як застосунок їх зчитує, без MAC-адрес, серійних номерів і вашого імені "
                     "користувача. Ви побачите текст до збереження, і нічого не надсилається.",
        "rep_listen": "Також прослуховувати пристрої {n} с",
        "rep_listen_tip": "Лише приймає те, що пристрої надсилають каналами виробника; клавіатури та миші "
                          "ніколи не прослуховуються. Користуйтеся пристроєм як зазвичай, але не вводьте тим "
                          "часом нічого особистого.",
        "rep_create": "Створити звіт",
        "rep_cancel": "Скасувати",
        "rep_working": "Збирання інформації…",
        "rep_listening": "Прослуховування пристроїв ({n} с)…",
        "rep_ready": "Звіт готовий. Прочитайте його та видаліть усе, чим не хочете ділитися.",
        "rep_cancelled": "Створення звіту скасовано.",
        "rep_failed": "Не вдалося створити звіт.",
        "rep_preview": "Текст звіту",
        "rep_copy": "Копіювати",
        "rep_copied": "Скопійовано в буфер обміну.",
        "rep_save": "Зберегти…",
        "rep_filter": "Текстові файли",
        "rep_saved": "Збережено як {name}.",
        "rep_save_failed": "Не вдалося зберегти файл.",
        "rep_issue": "Відкрити форму звіту на GitHub",
        "rep_close": "Закрити",
    },
    "nl": {
        "rep_menu": "Apparaatrapport maken…",
        "rep_title": "Apparaatrapport",
        "rep_intro": "Maakt een tekstbestand om bij een issue te voegen wanneer een apparaat ontbreekt of "
                     "een verkeerde waarde toont. Het bevat de verbonden apparaten en hoe de app ze "
                     "uitleest, zonder MAC-adressen, serienummers of je gebruikersnaam. Je ziet de tekst "
                     "voordat je die opslaat en er wordt niets verzonden.",
        "rep_listen": "Ook {n} seconden naar de apparaten luisteren",
        "rep_listen_tip": "Ontvangt alleen wat de apparaten via hun fabrikantkanalen versturen; naar "
                          "toetsenborden en muizen wordt nooit geluisterd. Gebruik het apparaat normaal, "
                          "maar typ ondertussen niets privés.",
        "rep_create": "Rapport maken",
        "rep_cancel": "Annuleren",
        "rep_working": "Informatie verzamelen…",
        "rep_listening": "Luisteren naar de apparaten ({n} seconden)…",
        "rep_ready": "Rapport klaar. Lees het en verwijder wat je niet wilt delen.",
        "rep_cancelled": "Rapport geannuleerd.",
        "rep_failed": "Het rapport kon niet worden gemaakt.",
        "rep_preview": "Rapporttekst",
        "rep_copy": "Kopiëren",
        "rep_copied": "Gekopieerd naar het klembord.",
        "rep_save": "Opslaan…",
        "rep_filter": "Tekstbestanden",
        "rep_saved": "Opgeslagen als {name}.",
        "rep_save_failed": "Het bestand kon niet worden opgeslagen.",
        "rep_issue": "Het meldingsformulier op GitHub openen",
        "rep_close": "Sluiten",
    },
    "zh-tw": {
        "rep_menu": "建立裝置報告…",
        "rep_title": "裝置報告",
        "rep_intro": "當某個裝置未顯示或數值錯誤時，建立可附加到 issue 的文字檔。內容列出已連線的裝置，"
                     "以及應用程式讀取它們的方式，不包含 MAC 位址、序號或您的使用者名稱。儲存前您可以先"
                     "檢視全文，且不會傳送任何內容。",
        "rep_listen": "同時監聽裝置 {n} 秒",
        "rep_listen_tip": "僅接收裝置透過廠商通道傳送的資料；絕不監聽鍵盤和滑鼠。請照常使用裝置，但這段期間請勿輸入任何私人內容。",
        "rep_create": "建立報告",
        "rep_cancel": "取消",
        "rep_working": "正在收集資訊…",
        "rep_listening": "正在監聽裝置（{n} 秒）…",
        "rep_ready": "報告已完成。請閱讀並刪除您不想分享的內容。",
        "rep_cancelled": "已取消建立報告。",
        "rep_failed": "無法建立報告。",
        "rep_preview": "報告內容",
        "rep_copy": "複製",
        "rep_copied": "已複製到剪貼簿。",
        "rep_save": "儲存…",
        "rep_filter": "文字檔",
        "rep_saved": "已儲存為 {name}。",
        "rep_save_failed": "無法儲存檔案。",
        "rep_issue": "在 GitHub 上開啟回報表單",
        "rep_close": "關閉",
    },
}
