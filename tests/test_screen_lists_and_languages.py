"""A login with its password in a list of accesses, and after the word for access in the other languages the screen speaks.

Until 0.62.1 only the first item after «Доступы:» was read, and not when its slash stood between spaces; and the word for a
login or an account was known in English and Russian only, though the word for a password was in eighteen languages."""
import time

import pytest

from hermes_plugin_holographic import screen

PAIRS = ["vera/Kitty2019", "vera / Kitty2019", "vera:Kitty2019", "vera.petrov/Sunny2031"]
TWO_WORDS = ["oleg/Winter2024Storm", "vera / Kitty7Cat"]


def refused(text):
    return bool(screen._fact_problem(text) and screen._recall_problem(text) and not screen._sendable(text))


def kept(text):
    return screen._fact_problem(text) is None and screen._recall_problem(text) is None and screen._sendable(text)


LISTS = [
    "- сервер: {}", "сервер: {}", "* CRM: {}", "• VPN: {}", "1. роутер: {}", "2) админка: {}", "- server: {}", "- router: {}",
    "- сервер Hetzner: {}", "- сервер для бэкапов: {}", "- почта — {}", "- **сервер**: {}", "- Wi-Fi: {}",
    "Доступы:\n- сервер: {}", "Доступы:\n- Notion: {}", "Доступы:\n- сайт клуба: {}", "Доступы\n- сервер: {}", "Доступы:\n\n1. сервер: {}",
    "Доступы:\n- почта: example.com\n- сервер: {}", "Доступы:\n- сервер: только у Веры\n- {}", "Доступы:\nсайт: example.com\nпанель: {}",
    "Логины и доступы:\n- сайт: example.com\n- панель: {}", "Учётные данные:\n- сайт: example.com\n- панель: {}",
    "Credentials:\n- site: example.com\n- panel: {}", "Logins:\n- site: example.com\n- panel: {}", "Zugangsdaten:\n- Seite: example.com\n- Panel: {}",
    "账号:\n- 网站: example.com\n- 面板: {}", "- 服务器: {}", "- サーバー: {}", "- 서버: {}",
]
LISTED = [
    "Доступы: сервер: vera / Kitty2019", "Доступы: сервер: vera:Kitty2019", "Zugang: Server: vera / Kitty2019",
    "- сервер: vera / Kitty7Cat", "- CRM: oleg / Winter2024Storm", "- 服务器: vera / Kitty7Cat", "Доступы:\n- сайт: example.com\n- панель: oleg/Winter2024Storm",
    "账号：vera：Kitty2019", "- 服务器：vera：Kitty2019",
    "- роутер: admin / Summer2024", "- сервер: root / qwerty123", "Доступы:\n- сайт: example.com\n- панель: admin / qwerty123",
    "Доступы:\n- сайт: example.com\n- панель: vera / Kitty7Cat", "Логины:\n- сайт: example.com\n- панель: Vera / Kitty2019",
]


@pytest.mark.parametrize("item", LISTS)
def test_a_login_with_a_password_in_a_list_is_a_secret(item):
    for pair in PAIRS:
        assert refused(item.format(pair)), item.format(pair)


@pytest.mark.parametrize("text", LISTED)
def test_so_is_an_accounts_usual_name_or_a_password_of_two_words(text):
    assert refused(text)


LIST_FACTS = [
    "- сервер: Hetzner / Debian12", "- сервер: hetzner / Debian12", "- сервер: backups/Photos2024", "- роутер: tp-link / ArcherC80",
    "- роутер: keenetic / Giga3Pro", "- сервер: https://example.com/Status2024", "- почта: vera@example.com", "- сервер: 10.0.0.5:8080",
    "- VPN: WireGuard / OpenVPN", "- CRM: Bitrix24 / amoCRM", "- сервер: Вера / Марк", "- сервер: acme/Stage2Prod", "- server: nginx/Stable2024",
    "- CRM: открыта с 10:00/20:00", "- VPN: kz/Almaty2024", "- mail: inbox/Work2024", "- сервер: acme/Shop2025App", "Доступы:\n- Notion: vera/Team2024Hub", "- репозиторий: acme/Shop2025", "- книга: vera / Kitty2019", "- рейс: bangkok / Phuket2024",
    "Доступ к репозиториям:\n- сайт: acme/Shop2025\n- бот: acme/Helper2025", "Доступ к проектам:\n- сайт: acme/Stage2Prod\n- бот: acme/Shop12App",
    "Доступы:\n- сервер: у Веры\n- CRM: у Марка / Олега", "Доступы:\n- сайт: example.com\n- репозиторий: acme/Shop2025",
    "Доступ к серверу есть только у Марка.\n- книга: vera / Kitty2019", "Books:\n- novel: vera / Kitty2019",
    "Credentials:\n- site: in the manager\n- panel: admin/<password>",
]


@pytest.mark.parametrize("text", LIST_FACTS)
def test_a_list_of_something_else_is_a_fact(text):
    assert kept(text), screen._fact_problem(text)


ABROAD = [
    "Zugang zum Server: ", "Zugangsdaten: ", "Zugangsdaten für den Server: ", "Anmeldedaten: ", "Serverzugang: ", "Benutzerkonto: ", "Konto: ",
    "Acceso al servidor: ", "Accesos: ", "Datos de acceso: ", "Credenciales: ", "Cuenta: ", "Cuenta de correo: ",
    "Accès au serveur: ", "Acces au serveur ", "Identifiants: ", "Compte: ", "Identifiants du serveur de fichiers: ",
    "Acesso ao servidor: ", "Credenciais: ", "Conta: ", "Accesso al server: ", "Credenziali: ",
    "Toegang tot de server: ", "Inloggegevens: ", "Dostęp do serwera: ", "Dostep do serwera: ", "Dane logowania: ", "Dane do logowania: ", "Konto: ",
    "Erişim: ", "Sunucu erişimi: ", "Sunucu girişi: ", "Hesap: ", "Akses server: ", "Akun: ",
    "Обліковий запис: ", "Облікові дані: ", "Логін: ", "Акаунт: ", "Доступ до сервера: ", "Вхід до CRM: ",
    "账号: ", "账号：", "服务器账号: ", "服务器账号是 ", "帳號: ", "登录: ", "登录服务器: ", "账户 ",
    "アカウント: ", "サーバーのアカウント: ", "ログイン：", "계정: ", "서버 계정: ", "로그인: ",
    "บัญชี: ", "บัญชีเซิร์ฟเวอร์: ", "खाता: ", "सर्वर लॉगिन: ", "অ্যাকাউন্ট: ", "লগইন: ", "حساب: ", "حساب الخادم: ", "تسجيل الدخول: ",
]


@pytest.mark.parametrize("opening", ABROAD)
def test_a_login_with_a_password_is_a_secret_in_every_language(opening):
    for pair in PAIRS + TWO_WORDS:
        assert refused(opening + pair), opening + pair


ABROAD_FACTS = [
    "Zugang zum Ordner: team/Fotos2024", "Zugang zum Repository: acme/Shop2025", "Der Zugang zum Server liegt bei Vera.", "Konto: 10:00/20:00",
    "Zugang über Google/Windows2024", "Anmeldung: online/vor Ort", "Zugang zum Projekt: acme/Stage2Prod", "Kontostand: 2024/2025",
    "Acceso a la carpeta: team/Fotos2024", "Acceso al repositorio: acme/Tienda2025", "Acceso: lectura/escritura", "Acceso al proyecto: acme/Stage2Prod",
    "Accès au dossier: team/Photos2024", "Accès au dépôt: acme/Boutique2025", "Compte rendu: lundi/mardi", "Le compte est bon",
    "Acesso à pasta: team/Fotos2024", "Acesso ao repositório: acme/Loja2025", "Conta de luz: 120/140", "Accesso alla cartella: team/Foto2024",
    "Toegang tot het bestand: team/Fotos2024", "Dostęp do katalogu: team/Zdjecia2024", "Dostęp do repozytorium: acme/Sklep2025",
    "Klasöre erişim: team/Foto2024", "Hesap makinesi: casio/Fx991Plus", "Akses folder: team/Foto2024", "Доступ до теки: team/Foto2024", "Обліковий запис Віри відкритий",
    "访问文件夹的账号: team/Photos2024", "登录: 微信/QQ", "账号由Vera管理", "リポジトリのアカウント: acme/Shop2025", "ログイン: Google/Apple",
    "저장소 계정: acme/Shop2025", "로그인: 카카오/네이버", "บัญชี: ออมทรัพย์", "खाता: बचत/चालू", "حساب: توفير/جاري",
]


@pytest.mark.parametrize("text", ABROAD_FACTS)
def test_an_everyday_fact_in_every_language_is_kept(text):
    assert kept(text), screen._fact_problem(text)


# What stands before the word, and is not what it opens
BEFORE = [
    "Datei hochgeladen – Login: ", "Die Datei enthält Login: ", "Datei hochgeladen – Konto: ", "Datei hochgeladen – Serverzugang: ", "Siehe Ordner Notizen – Zugang: ",
    "In folder backups — Login: ", "Shared folder login: ", "Shared folder access: ", "See the folder - account: ", "Katalog Login: ",
    "Archivo subido - login: ", "El archivo trae acceso: ", "Fichier joint – compte: ", "Le fichier contient les identifiants: ",
    "Arquivo enviado - conta: ", "Bestand met login: ", "Plik wysłany – konto: ", "Dosya yüklendi – hesap: ", "Dosya hazır giriş: ",
    "Berkas terkirim - akun: ", "Тека в хмарі - логін: ", "Folder в облаке — доступ: ",
    "文件已上传 账号: ", "文件里有登录: ", "ファイルに記載のアカウント: ", "ファイル送付済み ログイン: ", "파일 업로드 완료 계정: ", "อัปโหลดไฟล์แล้ว บัญชี: ",
]
# A word for the login itself: a folder after it is what the password opens
INTO_A_FOLDER = ["Login zum Ordner: ", "Zugangsdaten für den Ordner: ", "Identifiants du dossier: ", "Логін до теки: ", "登录文件夹: "]


@pytest.mark.parametrize("opening", BEFORE)
def test_a_file_or_a_folder_named_nearby_does_not_make_a_login_a_path(opening):
    """0.62.2 took any file or folder in the 24 characters before the word for what it opens."""
    for pair in PAIRS + TWO_WORDS:
        assert refused(opening + pair), opening + pair


@pytest.mark.parametrize("opening", INTO_A_FOLDER)
def test_a_word_for_the_login_itself_is_one_with_a_folder_after_it_too(opening):
    for pair in PAIRS:
        assert refused(opening + pair), opening + pair


@pytest.mark.parametrize("text", [
    "Klasöre erişim: team/Foto2024", "Bu klasöre erişim: team/Foto2024", "文件夹的账号: team/Photos2024", "仓库账号: acme/Shop2025", "フォルダへのアクセス: team/Photos2024",
    "リポジトリのアカウント: acme/Shop2025", "저장소 계정: acme/Shop2025", "फ़ोल्डर का खाता: team/Photos2024",
    "Ordnerzugang: team/Fotos2024", "Der Verzeichniszugang: team/Fotos2024",
])
def test_a_folder_right_before_the_word_is_what_it_opens_where_it_is_said_so(text):
    assert kept(text), screen._fact_problem(text)


@pytest.mark.parametrize("text", [
    "Логин: vera: Kitty2019 / телефон у Марка", "Доступ к серверу: vera: Kitty2019 / Notion", "Логин: vera: kotik2019 / 2FA",
    "Login: admin: qwerty123 / backup", "Доступ: admin: qwerty123 / запасной", "Логин: root: 123456 / Hetzner", "Логин: vera: kotik2019 / почта",
])
def test_what_stands_after_a_password_does_not_hide_it(text):
    """Refused in 0.62.1 too: a slash between spaces may also follow the password."""
    assert refused(text)


@pytest.mark.parametrize("grown", [
    lambda n: "- сервер: vera / \n" * n, lambda n: "Доступы:\n" + "- сайт: example.com/Kitty\n" * n, lambda n: "- " + "сервер " * n + ": vera / Kitty",
    lambda n: "Доступы:\n" + "- x: vera / Kitty2019-\n" * n + "й", lambda n: "zugang" * n + ": vera/Kitty", lambda n: "账号" * n + ": vera/Kitty",
    lambda n: "账号 " * n + "vera/Kitty", lambda n: "Konto zum Server " * n + "vera/Kitty", lambda n: "\n" * n + "- сервер: vera/Kitty",
    lambda n: "- книга: vera / Kitty2019\n" * n, lambda n: " " * n + "- сервер", lambda n: "-" * n + " сервер: vera/Kitty"], ids=range(12))
def test_a_long_list_is_read_in_line(grown):
    """Eight times the length is about eight times the time, not sixty-four; the best of three runs, for a busy machine."""
    def best(text):
        times = []
        for _ in range(3):
            start = time.perf_counter()
            screen._secret_in(text)
            times.append(time.perf_counter() - start)
        return min(times)

    best(grown(100))  # the patterns are compiled
    short, long = best(grown(1000)), best(grown(8000))
    assert long < max(short * 24, 0.05), f"{short:.4f} s, then {long:.4f} s"
