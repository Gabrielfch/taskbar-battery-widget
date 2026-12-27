"""Strings of the device report window (Settings > Create device report).

STRINGS = {lang: {key: text}}; merged into the main tables by i18n._merge_feature_strings.
Every language carries the same keys and the same {placeholders}.
"""
from __future__ import annotations

STRINGS: dict[str, dict[str, str]] = {
    "en": {
        "rep_menu": "Create device report…",
        "rep_title": "Device report",
        "rep_intro": "Creates a text file to attach to an issue when a device is missing or shows a wrong value. "
                     "It lists the connected devices and how the app reads them, without MAC addresses, serial "
                     "numbers or your user name. You can review and edit it before saving, and nothing is sent.",
        "rep_listen": "Also listen to the devices for {n} seconds",
        "rep_listen_tip": "The app then also receives what the devices send on their manufacturer channels, not "
                          "on the keyboard and mouse channels. Some keyboards repeat the keys there, so do not "
                          "type passwords or anything private meanwhile. Known addresses and names are hidden, "
                          "but check these lines before sharing them.",
        "rep_create": "Create report",
        "rep_cancel": "Cancel",
        "rep_working": "Collecting information…",
        "rep_listening": "Listening to the devices ({n} seconds)…",
        "rep_ready": "Report ready. Read it and delete anything you do not want to share.",
        "rep_cancelled": "Report cancelled.",
        "rep_failed": "The report could not be created. Try again.",
        "rep_preview": "Report text",
        "rep_empty": "The report will appear here.",
        "rep_replace": "Create a new report? Your changes to this one will be lost.",
        "rep_copy": "Copy",
        "rep_copied": "Copied to the clipboard.",
        "rep_save": "Save…",
        "rep_filter": "Text files",
        "rep_saved": "Saved as {name}. Drag it into the form on GitHub.",
        "rep_save_failed": "The file could not be saved. Try another folder.",
        "rep_issue": "Open the report form on GitHub",
        "rep_close": "Close",
    },
    "es": {
        "rep_menu": "Crear informe de dispositivo…",
        "rep_title": "Informe de dispositivo",
        "rep_intro": "Crea un archivo de texto para adjuntar a una incidencia cuando falta un dispositivo o "
                     "muestra un valor erróneo. Recoge los dispositivos conectados y cómo los lee la aplicación, "
                     "sin direcciones MAC, números de serie ni tu nombre de usuario. Puedes revisarlo y editarlo "
                     "antes de guardarlo, y no se envía nada.",
        "rep_listen": "Escuchar también los dispositivos durante {n} segundos",
        "rep_listen_tip": "La aplicación recibe además lo que los dispositivos envían por sus canales de "
                          "fabricante, no por los canales de teclado y ratón. Algunos teclados repiten ahí las "
                          "teclas, así que no escribas contraseñas ni nada privado mientras tanto. Las "
                          "direcciones y los nombres conocidos se ocultan, pero revisa esas líneas antes de "
                          "compartirlas.",
        "rep_create": "Crear informe",
        "rep_cancel": "Cancelar",
        "rep_working": "Recopilando información…",
        "rep_listening": "Escuchando los dispositivos ({n} segundos)…",
        "rep_ready": "Informe listo. Léelo y borra lo que no quieras compartir.",
        "rep_cancelled": "Informe cancelado.",
        "rep_failed": "No se pudo crear el informe. Inténtalo de nuevo.",
        "rep_preview": "Texto del informe",
        "rep_empty": "El informe aparecerá aquí.",
        "rep_replace": "¿Crear un informe nuevo? Se perderán tus cambios en este.",
        "rep_copy": "Copiar",
        "rep_copied": "Copiado al portapapeles.",
        "rep_save": "Guardar…",
        "rep_filter": "Archivos de texto",
        "rep_saved": "Guardado como {name}. Arrástralo al formulario de GitHub.",
        "rep_save_failed": "No se pudo guardar el archivo. Prueba con otra carpeta.",
        "rep_issue": "Abrir el formulario de informe en GitHub",
        "rep_close": "Cerrar",
    },
    "pt": {
        "rep_menu": "Criar relatório de dispositivo…",
        "rep_title": "Relatório de dispositivo",
        "rep_intro": "Cria um arquivo de texto para anexar a uma issue quando um dispositivo não aparece ou "
                     "mostra um valor errado. Ele lista os dispositivos conectados e como o aplicativo os lê, "
                     "sem endereços MAC, números de série nem seu nome de usuário. Você pode revisá-lo e "
                     "editá-lo antes de salvar, e nada é enviado.",
        "rep_listen": "Também escutar os dispositivos por {n} segundos",
        "rep_listen_tip": "O aplicativo também recebe o que os dispositivos enviam pelos canais do fabricante, "
                          "não pelos canais de teclado e mouse. Alguns teclados repetem as teclas ali, então não "
                          "digite senhas nem nada privado enquanto isso. Endereços e nomes conhecidos são "
                          "ocultados, mas confira essas linhas antes de compartilhá-las.",
        "rep_create": "Criar relatório",
        "rep_cancel": "Cancelar",
        "rep_working": "Coletando informações…",
        "rep_listening": "Escutando os dispositivos ({n} segundos)…",
        "rep_ready": "Relatório pronto. Leia-o e apague o que não quiser compartilhar.",
        "rep_cancelled": "Relatório cancelado.",
        "rep_failed": "Não foi possível criar o relatório. Tente novamente.",
        "rep_preview": "Texto do relatório",
        "rep_empty": "O relatório aparecerá aqui.",
        "rep_replace": "Criar um novo relatório? Suas alterações neste serão perdidas.",
        "rep_copy": "Copiar",
        "rep_copied": "Copiado para a área de transferência.",
        "rep_save": "Salvar…",
        "rep_filter": "Arquivos de texto",
        "rep_saved": "Salvo como {name}. Arraste-o para o formulário no GitHub.",
        "rep_save_failed": "Não foi possível salvar o arquivo. Tente outra pasta.",
        "rep_issue": "Abrir o formulário de relato no GitHub",
        "rep_close": "Fechar",
    },
    "fr": {
        "rep_menu": "Créer un rapport d’appareil…",
        "rep_title": "Rapport d’appareil",
        "rep_intro": "Crée un fichier texte à joindre à un ticket lorsqu’un appareil manque ou affiche une "
                     "valeur erronée. Il liste les appareils connectés et la façon dont l’application les lit, "
                     "sans adresses MAC, numéros de série ni votre nom d’utilisateur. Vous pouvez le relire et "
                     "le modifier avant de l’enregistrer, et rien n’est envoyé.",
        "rep_listen": "Écouter aussi les appareils pendant {n} secondes",
        "rep_listen_tip": "L’application reçoit alors aussi ce que les appareils envoient sur leurs canaux "
                          "fabricant, pas sur les canaux clavier et souris. Certains claviers y répètent les "
                          "touches : ne saisissez ni mot de passe ni rien de privé pendant ce temps. Les "
                          "adresses et noms connus sont masqués, mais vérifiez ces lignes avant de les partager.",
        "rep_create": "Créer le rapport",
        "rep_cancel": "Annuler",
        "rep_working": "Collecte des informations…",
        "rep_listening": "Écoute des appareils ({n} secondes)…",
        "rep_ready": "Rapport prêt. Lisez-le et supprimez ce que vous ne voulez pas partager.",
        "rep_cancelled": "Rapport annulé.",
        "rep_failed": "Impossible de créer le rapport. Réessayez.",
        "rep_preview": "Texte du rapport",
        "rep_empty": "Le rapport apparaîtra ici.",
        "rep_replace": "Créer un nouveau rapport ? Vos modifications de celui-ci seront perdues.",
        "rep_copy": "Copier",
        "rep_copied": "Copié dans le presse-papiers.",
        "rep_save": "Enregistrer…",
        "rep_filter": "Fichiers texte",
        "rep_saved": "Enregistré sous {name}. Faites-le glisser dans le formulaire sur GitHub.",
        "rep_save_failed": "Impossible d’enregistrer le fichier. Essayez un autre dossier.",
        "rep_issue": "Ouvrir le formulaire de signalement sur GitHub",
        "rep_close": "Fermer",
    },
    "ru": {
        "rep_menu": "Создать отчёт об устройстве…",
        "rep_title": "Отчёт об устройстве",
        "rep_intro": "Создаёт текстовый файл, который можно приложить к обращению (issue), если устройство не "
                     "отображается или показывает неверное значение. В нём перечислены подключённые устройства и "
                     "то, как приложение их считывает, без MAC-адресов, серийных номеров и вашего имени "
                     "пользователя. Перед сохранением его можно просмотреть и отредактировать, и ничего не "
                     "отправляется.",
        "rep_listen": "Также прослушивать устройства {n} с",
        "rep_listen_tip": "Тогда приложение также принимает то, что устройства отправляют по каналам "
                          "производителя, но не по каналам клавиатуры и мыши. Некоторые клавиатуры повторяют там "
                          "нажатия клавиш, поэтому не набирайте в это время пароли и ничего личного. Известные "
                          "адреса и имена скрываются, но проверьте эти строки перед отправкой.",
        "rep_create": "Создать отчёт",
        "rep_cancel": "Отмена",
        "rep_working": "Сбор информации…",
        "rep_listening": "Прослушивание устройств ({n} с)…",
        "rep_ready": "Отчёт готов. Прочитайте его и удалите всё, чем не хотите делиться.",
        "rep_cancelled": "Создание отчёта отменено.",
        "rep_failed": "Не удалось создать отчёт. Повторите попытку.",
        "rep_preview": "Текст отчёта",
        "rep_empty": "Здесь появится отчёт.",
        "rep_replace": "Создать новый отчёт? Ваши изменения в этом будут потеряны.",
        "rep_copy": "Копировать",
        "rep_copied": "Скопировано в буфер обмена.",
        "rep_save": "Сохранить…",
        "rep_filter": "Текстовые файлы",
        "rep_saved": "Сохранено как {name}. Перетащите файл в форму на GitHub.",
        "rep_save_failed": "Не удалось сохранить файл. Попробуйте другую папку.",
        "rep_issue": "Открыть форму отчёта на GitHub",
        "rep_close": "Закрыть",
    },
    "zh": {
        "rep_menu": "生成设备报告…",
        "rep_title": "设备报告",
        "rep_intro": "当某个设备未显示或数值错误时，生成一个可附加到 issue 的文本文件。它列出已连接的设备以及应用"
                     "读取它们的方式，不包含 MAC 地址、序列号或您的用户名。保存前您可以查看并编辑，且不会发送任何"
                     "内容。",
        "rep_listen": "同时监听设备 {n} 秒",
        "rep_listen_tip": "此时应用还会接收设备通过厂商通道发送的数据，但不接收键盘和鼠标通道的数据。有些键盘会在"
                          "厂商通道上重复按键，因此在此期间请勿输入密码或任何隐私内容。已知的地址和名称会被隐藏，"
                          "但分享前请检查这些行。",
        "rep_create": "生成报告",
        "rep_cancel": "取消",
        "rep_working": "正在收集信息…",
        "rep_listening": "正在监听设备（{n} 秒）…",
        "rep_ready": "报告已就绪。请阅读并删除您不想分享的内容。",
        "rep_cancelled": "已取消生成报告。",
        "rep_failed": "无法生成报告。请重试。",
        "rep_preview": "报告内容",
        "rep_empty": "报告将显示在此处。",
        "rep_replace": "要生成新报告吗？您对当前报告所做的更改将丢失。",
        "rep_copy": "复制",
        "rep_copied": "已复制到剪贴板。",
        "rep_save": "保存…",
        "rep_filter": "文本文件",
        "rep_saved": "已保存为 {name}。请将其拖到 GitHub 上的表单中。",
        "rep_save_failed": "无法保存文件。请尝试其他文件夹。",
        "rep_issue": "在 GitHub 上打开报告表单",
        "rep_close": "关闭",
    },
    "ja": {
        "rep_menu": "デバイスレポートを作成…",
        "rep_title": "デバイスレポート",
        "rep_intro": "デバイスが表示されない、または値が正しくない場合に、issue に添付するテキストファイルを作成"
                     "します。接続中のデバイスと、アプリによる読み取り方法を一覧にします。MAC アドレス、シリアル"
                     "番号、ユーザー名は含まれません。保存する前に内容を確認して編集でき、何も送信されません。",
        "rep_listen": "デバイスからの受信も {n} 秒間行う",
        "rep_listen_tip": "この場合、デバイスがメーカー独自のチャンネルで送る内容もアプリが受信します。キーボード"
                          "とマウスのチャンネルは受信しません。一部のキーボードはメーカー独自のチャンネルでもキー"
                          "入力を繰り返すため、その間はパスワードや個人的な内容を入力しないでください。既知のアド"
                          "レスと名前は伏せられますが、共有する前にこれらの行を確認してください。",
        "rep_create": "レポートを作成",
        "rep_cancel": "キャンセル",
        "rep_working": "情報を収集しています…",
        "rep_listening": "デバイスから受信しています（{n} 秒）…",
        "rep_ready": "レポートができました。内容を読み、共有したくない部分は削除してください。",
        "rep_cancelled": "レポートの作成をキャンセルしました。",
        "rep_failed": "レポートを作成できませんでした。もう一度お試しください。",
        "rep_preview": "レポートの本文",
        "rep_empty": "ここにレポートが表示されます。",
        "rep_replace": "新しいレポートを作成しますか？このレポートへの変更は失われます。",
        "rep_copy": "コピー",
        "rep_copied": "クリップボードにコピーしました。",
        "rep_save": "保存…",
        "rep_filter": "テキストファイル",
        "rep_saved": "{name} として保存しました。GitHub のフォームにドラッグしてください。",
        "rep_save_failed": "ファイルを保存できませんでした。別のフォルダーをお試しください。",
        "rep_issue": "GitHub の報告フォームを開く",
        "rep_close": "閉じる",
    },
    "de": {
        "rep_menu": "Gerätebericht erstellen…",
        "rep_title": "Gerätebericht",
        "rep_intro": "Erstellt eine Textdatei zum Anhängen an ein Issue, wenn ein Gerät fehlt oder einen "
                     "falschen Wert anzeigt. Sie listet die verbundenen Geräte auf und wie die App sie ausliest, "
                     "ohne MAC-Adressen, Seriennummern oder deinen Benutzernamen. Du kannst sie vor dem "
                     "Speichern prüfen und bearbeiten, und nichts wird gesendet.",
        "rep_listen": "Zusätzlich {n} Sekunden lang auf die Geräte hören",
        "rep_listen_tip": "Die App empfängt dann auch, was die Geräte über ihre Herstellerkanäle senden, nicht "
                          "über die Tastatur- und Mauskanäle. Manche Tastaturen wiederholen dort die Tasten, "
                          "tippe währenddessen also keine Passwörter oder etwas Privates. Bekannte Adressen und "
                          "Namen werden ausgeblendet, aber prüfe diese Zeilen, bevor du sie teilst.",
        "rep_create": "Bericht erstellen",
        "rep_cancel": "Abbrechen",
        "rep_working": "Informationen werden gesammelt…",
        "rep_listening": "Geräte werden abgehört ({n} Sekunden)…",
        "rep_ready": "Bericht fertig. Lies ihn und lösche alles, was du nicht teilen möchtest.",
        "rep_cancelled": "Bericht abgebrochen.",
        "rep_failed": "Der Bericht konnte nicht erstellt werden. Versuche es erneut.",
        "rep_preview": "Berichtstext",
        "rep_empty": "Hier erscheint der Bericht.",
        "rep_replace": "Neuen Bericht erstellen? Deine Änderungen an diesem gehen verloren.",
        "rep_copy": "Kopieren",
        "rep_copied": "In die Zwischenablage kopiert.",
        "rep_save": "Speichern…",
        "rep_filter": "Textdateien",
        "rep_saved": "Als {name} gespeichert. Ziehe die Datei in das Formular auf GitHub.",
        "rep_save_failed": "Die Datei konnte nicht gespeichert werden. Versuche einen anderen Ordner.",
        "rep_issue": "Meldeformular auf GitHub öffnen",
        "rep_close": "Schließen",
    },
    "it": {
        "rep_menu": "Crea report del dispositivo…",
        "rep_title": "Report del dispositivo",
        "rep_intro": "Crea un file di testo da allegare a una issue quando un dispositivo non compare o mostra "
                     "un valore errato. Elenca i dispositivi collegati e come l’app li legge, senza indirizzi "
                     "MAC, numeri di serie né il tuo nome utente. Puoi controllarlo e modificarlo prima di "
                     "salvarlo, e non viene inviato nulla.",
        "rep_listen": "Ascolta anche i dispositivi per {n} secondi",
        "rep_listen_tip": "L’app riceve anche ciò che i dispositivi inviano sui canali del produttore, non sui "
                          "canali di tastiera e mouse. Alcune tastiere vi ripetono i tasti, quindi nel frattempo "
                          "non digitare password né nulla di privato. Indirizzi e nomi noti vengono nascosti, ma "
                          "controlla queste righe prima di condividerle.",
        "rep_create": "Crea report",
        "rep_cancel": "Annulla",
        "rep_working": "Raccolta delle informazioni…",
        "rep_listening": "Ascolto dei dispositivi ({n} secondi)…",
        "rep_ready": "Report pronto. Leggilo ed elimina ciò che non vuoi condividere.",
        "rep_cancelled": "Report annullato.",
        "rep_failed": "Impossibile creare il report. Riprova.",
        "rep_preview": "Testo del report",
        "rep_empty": "Il report apparirà qui.",
        "rep_replace": "Creare un nuovo report? Le modifiche a questo andranno perse.",
        "rep_copy": "Copia",
        "rep_copied": "Copiato negli appunti.",
        "rep_save": "Salva…",
        "rep_filter": "File di testo",
        "rep_saved": "Salvato come {name}. Trascinalo nel modulo su GitHub.",
        "rep_save_failed": "Impossibile salvare il file. Prova un’altra cartella.",
        "rep_issue": "Apri il modulo di segnalazione su GitHub",
        "rep_close": "Chiudi",
    },
    "ko": {
        "rep_menu": "장치 보고서 만들기…",
        "rep_title": "장치 보고서",
        "rep_intro": "장치가 표시되지 않거나 잘못된 값이 표시될 때 이슈에 첨부할 텍스트 파일을 만듭니다. 연결된 "
                     "장치와 앱이 장치를 읽는 방식을 나열하며, MAC 주소, 일련 번호, 사용자 이름은 포함하지 "
                     "않습니다. 저장하기 전에 내용을 검토하고 편집할 수 있으며 아무것도 전송되지 않습니다.",
        "rep_listen": "{n}초 동안 장치 신호도 수신",
        "rep_listen_tip": "이때 앱은 장치가 제조사 채널로 보내는 내용도 받으며, 키보드와 마우스 채널은 받지 "
                          "않습니다. 일부 키보드는 제조사 채널에도 키 입력을 반복해서 보내므로, 그동안 "
                          "비밀번호나 개인적인 내용은 입력하지 마세요. 알려진 주소와 이름은 가려지지만, 공유하기 "
                          "전에 해당 줄을 확인하세요.",
        "rep_create": "보고서 만들기",
        "rep_cancel": "취소",
        "rep_working": "정보를 수집하는 중…",
        "rep_listening": "장치 신호를 수신하는 중 ({n}초)…",
        "rep_ready": "보고서가 준비되었습니다. 읽어 보고 공유하고 싶지 않은 내용은 삭제하세요.",
        "rep_cancelled": "보고서 만들기를 취소했습니다.",
        "rep_failed": "보고서를 만들 수 없습니다. 다시 시도하세요.",
        "rep_preview": "보고서 내용",
        "rep_empty": "보고서가 여기에 표시됩니다.",
        "rep_replace": "새 보고서를 만드시겠습니까? 이 보고서에서 변경한 내용은 사라집니다.",
        "rep_copy": "복사",
        "rep_copied": "클립보드에 복사했습니다.",
        "rep_save": "저장…",
        "rep_filter": "텍스트 파일",
        "rep_saved": "{name}(으)로 저장했습니다. GitHub의 양식에 끌어다 놓으세요.",
        "rep_save_failed": "파일을 저장할 수 없습니다. 다른 폴더를 사용해 보세요.",
        "rep_issue": "GitHub에서 제보 양식 열기",
        "rep_close": "닫기",
    },
    "pl": {
        "rep_menu": "Utwórz raport o urządzeniu…",
        "rep_title": "Raport o urządzeniu",
        "rep_intro": "Tworzy plik tekstowy do dołączenia do zgłoszenia (issue), gdy brakuje urządzenia lub "
                     "pokazuje ono błędną wartość. Zawiera listę podłączonych urządzeń i sposób, w jaki "
                     "aplikacja je odczytuje, bez adresów MAC, numerów seryjnych i nazwy użytkownika. Przed "
                     "zapisaniem możesz go przejrzeć i edytować, a nic nie jest wysyłane.",
        "rep_listen": "Także nasłuchuj urządzeń przez {n} s",
        "rep_listen_tip": "Aplikacja odbiera wtedy także to, co urządzenia wysyłają kanałami producenta, ale nie "
                          "kanałami klawiatury i myszy. Niektóre klawiatury powtarzają tam naciśnięcia klawiszy, "
                          "więc w tym czasie nie wpisuj haseł ani niczego prywatnego. Znane adresy i nazwy są "
                          "ukrywane, ale sprawdź te wiersze przed udostępnieniem.",
        "rep_create": "Utwórz raport",
        "rep_cancel": "Anuluj",
        "rep_working": "Zbieranie informacji…",
        "rep_listening": "Nasłuchiwanie urządzeń ({n} s)…",
        "rep_ready": "Raport gotowy. Przeczytaj go i usuń to, czego nie chcesz udostępniać.",
        "rep_cancelled": "Anulowano tworzenie raportu.",
        "rep_failed": "Nie można utworzyć raportu. Spróbuj ponownie.",
        "rep_preview": "Treść raportu",
        "rep_empty": "Tutaj pojawi się raport.",
        "rep_replace": "Utworzyć nowy raport? Zmiany w obecnym zostaną utracone.",
        "rep_copy": "Kopiuj",
        "rep_copied": "Skopiowano do schowka.",
        "rep_save": "Zapisz…",
        "rep_filter": "Pliki tekstowe",
        "rep_saved": "Zapisano jako {name}. Przeciągnij plik do formularza w serwisie GitHub.",
        "rep_save_failed": "Nie można zapisać pliku. Spróbuj użyć innego folderu.",
        "rep_issue": "Otwórz formularz zgłoszenia w serwisie GitHub",
        "rep_close": "Zamknij",
    },
    "tr": {
        "rep_menu": "Cihaz raporu oluştur…",
        "rep_title": "Cihaz raporu",
        "rep_intro": "Bir cihaz görünmediğinde veya yanlış bir değer gösterdiğinde bir issue'ya eklemek üzere "
                     "bir metin dosyası oluşturur. Bağlı cihazları ve uygulamanın onları nasıl okuduğunu "
                     "listeler; MAC adresleri, seri numaraları veya kullanıcı adınız yer almaz. Kaydetmeden önce "
                     "inceleyip düzenleyebilirsiniz ve hiçbir şey gönderilmez.",
        "rep_listen": "Cihazları ayrıca {n} saniye dinle",
        "rep_listen_tip": "Bu durumda uygulama, cihazların üretici kanallarından gönderdiklerini de alır; klavye "
                          "ve fare kanallarından almaz. Bazı klavyeler tuşları orada da yineler, bu yüzden bu "
                          "sırada parola veya özel hiçbir şey yazmayın. Bilinen adresler ve adlar gizlenir, "
                          "ancak paylaşmadan önce bu satırları kontrol edin.",
        "rep_create": "Rapor oluştur",
        "rep_cancel": "İptal",
        "rep_working": "Bilgiler toplanıyor…",
        "rep_listening": "Cihazlar dinleniyor ({n} saniye)…",
        "rep_ready": "Rapor hazır. Okuyun ve paylaşmak istemediğiniz her şeyi silin.",
        "rep_cancelled": "Rapor iptal edildi.",
        "rep_failed": "Rapor oluşturulamadı. Yeniden deneyin.",
        "rep_preview": "Rapor metni",
        "rep_empty": "Rapor burada görünecek.",
        "rep_replace": "Yeni bir rapor oluşturulsun mu? Bu rapordaki değişiklikleriniz kaybolacak.",
        "rep_copy": "Kopyala",
        "rep_copied": "Panoya kopyalandı.",
        "rep_save": "Kaydet…",
        "rep_filter": "Metin dosyaları",
        "rep_saved": "{name} olarak kaydedildi. Dosyayı GitHub'daki forma sürükleyin.",
        "rep_save_failed": "Dosya kaydedilemedi. Başka bir klasör deneyin.",
        "rep_issue": "GitHub'da bildirim formunu aç",
        "rep_close": "Kapat",
    },
    "uk": {
        "rep_menu": "Створити звіт про пристрій…",
        "rep_title": "Звіт про пристрій",
        "rep_intro": "Створює текстовий файл, який можна додати до звернення (issue), якщо пристрій не "
                     "відображається або показує хибне значення. У ньому перелічено підключені пристрої та те, "
                     "як застосунок їх зчитує, без MAC-адрес, серійних номерів і вашого імені користувача. Перед "
                     "збереженням його можна переглянути й відредагувати, і нічого не надсилається.",
        "rep_listen": "Також прослуховувати пристрої {n} с",
        "rep_listen_tip": "Тоді застосунок також приймає те, що пристрої надсилають каналами виробника, але не "
                          "каналами клавіатури та миші. Деякі клавіатури повторюють там натискання клавіш, тому "
                          "не вводьте тим часом паролі чи щось особисте. Відомі адреси й назви приховуються, але "
                          "перевірте ці рядки, перш ніж ділитися ними.",
        "rep_create": "Створити звіт",
        "rep_cancel": "Скасувати",
        "rep_working": "Збирання інформації…",
        "rep_listening": "Прослуховування пристроїв ({n} с)…",
        "rep_ready": "Звіт готовий. Прочитайте його та видаліть усе, чим не хочете ділитися.",
        "rep_cancelled": "Створення звіту скасовано.",
        "rep_failed": "Не вдалося створити звіт. Спробуйте ще раз.",
        "rep_preview": "Текст звіту",
        "rep_empty": "Тут з’явиться звіт.",
        "rep_replace": "Створити новий звіт? Ваші зміни в цьому буде втрачено.",
        "rep_copy": "Копіювати",
        "rep_copied": "Скопійовано в буфер обміну.",
        "rep_save": "Зберегти…",
        "rep_filter": "Текстові файли",
        "rep_saved": "Збережено як {name}. Перетягніть файл у форму на GitHub.",
        "rep_save_failed": "Не вдалося зберегти файл. Спробуйте іншу папку.",
        "rep_issue": "Відкрити форму звіту на GitHub",
        "rep_close": "Закрити",
    },
    "nl": {
        "rep_menu": "Apparaatrapport maken…",
        "rep_title": "Apparaatrapport",
        "rep_intro": "Maakt een tekstbestand om bij een issue te voegen wanneer een apparaat ontbreekt of een "
                     "verkeerde waarde toont. Het bevat de verbonden apparaten en hoe de app ze uitleest, zonder "
                     "MAC-adressen, serienummers of je gebruikersnaam. Je kunt het controleren en bewerken "
                     "voordat je het opslaat, en er wordt niets verzonden.",
        "rep_listen": "Ook {n} seconden naar de apparaten luisteren",
        "rep_listen_tip": "De app ontvangt dan ook wat de apparaten via hun fabrikantkanalen versturen, niet via "
                          "de toetsenbord- en muiskanalen. Sommige toetsenborden herhalen daar de toetsen, dus "
                          "typ ondertussen geen wachtwoorden of iets privés. Bekende adressen en namen worden "
                          "verborgen, maar controleer deze regels voordat je ze deelt.",
        "rep_create": "Rapport maken",
        "rep_cancel": "Annuleren",
        "rep_working": "Informatie verzamelen…",
        "rep_listening": "Luisteren naar de apparaten ({n} seconden)…",
        "rep_ready": "Rapport klaar. Lees het en verwijder wat je niet wilt delen.",
        "rep_cancelled": "Rapport geannuleerd.",
        "rep_failed": "Het rapport kon niet worden gemaakt. Probeer het opnieuw.",
        "rep_preview": "Rapporttekst",
        "rep_empty": "Het rapport verschijnt hier.",
        "rep_replace": "Een nieuw rapport maken? Je wijzigingen in dit rapport gaan verloren.",
        "rep_copy": "Kopiëren",
        "rep_copied": "Gekopieerd naar het klembord.",
        "rep_save": "Opslaan…",
        "rep_filter": "Tekstbestanden",
        "rep_saved": "Opgeslagen als {name}. Sleep het naar het formulier op GitHub.",
        "rep_save_failed": "Het bestand kon niet worden opgeslagen. Probeer een andere map.",
        "rep_issue": "Het meldingsformulier op GitHub openen",
        "rep_close": "Sluiten",
    },
    "zh-tw": {
        "rep_menu": "建立裝置報告…",
        "rep_title": "裝置報告",
        "rep_intro": "當某個裝置未顯示或數值錯誤時，建立可附加到 issue 的文字檔。內容列出已連線的裝置，以及應用程"
                     "式讀取它們的方式，不包含 MAC 位址、序號或您的使用者名稱。儲存前您可以檢視並編輯，且不會傳送"
                     "任何內容。",
        "rep_listen": "同時監聽裝置 {n} 秒",
        "rep_listen_tip": "此時應用程式也會接收裝置透過廠商通道傳送的資料，但不接收鍵盤和滑鼠通道的資料。有些鍵盤"
                          "會在廠商通道上重複按鍵，因此這段期間請勿輸入密碼或任何私人內容。已知的位址和名稱會被隱"
                          "藏，但分享前請檢查這幾行。",
        "rep_create": "建立報告",
        "rep_cancel": "取消",
        "rep_working": "正在收集資訊…",
        "rep_listening": "正在監聽裝置（{n} 秒）…",
        "rep_ready": "報告已完成。請閱讀並刪除您不想分享的內容。",
        "rep_cancelled": "已取消建立報告。",
        "rep_failed": "無法建立報告。請再試一次。",
        "rep_preview": "報告內容",
        "rep_empty": "報告會顯示在這裡。",
        "rep_replace": "要建立新報告嗎？您對目前報告所做的變更將會遺失。",
        "rep_copy": "複製",
        "rep_copied": "已複製到剪貼簿。",
        "rep_save": "儲存…",
        "rep_filter": "文字檔",
        "rep_saved": "已儲存為 {name}。請將檔案拖曳到 GitHub 上的表單。",
        "rep_save_failed": "無法儲存檔案。請嘗試其他資料夾。",
        "rep_issue": "在 GitHub 上開啟回報表單",
        "rep_close": "關閉",
    },
}
