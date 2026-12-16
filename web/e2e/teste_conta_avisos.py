"""
Login e notificações no Chrome (Playwright), com o build de produção servido por HTTP de verdade.

- Supabase Auth simulado em https://supa.test (código 123456 válido).
- API: ServicoLuna real; o token "tok-*" vira a conta "u:<email>".
- Push: a inscrição no serviço do Google é simulada (precisa de internet); a entrega da
  notificação ao service worker é real, via DevTools (ServiceWorker.deliverPushMessage).

O build precisa de VITE_SUPABASE_URL=https://supa.test e VITE_SUPABASE_PUBLISHABLE_KEY=sb_publishable_teste.
    python web/e2e/teste_conta_avisos.py
"""
import functools
import http.server
import json
import os
import socketserver
import sys
import tempfile
import threading
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ))
os.environ["LUNA_DB"] = str(Path(tempfile.mkdtemp()) / "conta.db")

from playwright.sync_api import expect, sync_playwright  # noqa: E402

from luna import push  # noqa: E402
from luna.armazenamento import repositorio_inscricoes, repositorio_lembretes  # noqa: E402
from luna.web.servico import ServicoLuna  # noqa: E402

os.environ["VAPID_PRIVATE_KEY"] = push.gerar_chave_privada()
BUILD = Path(os.environ.get("LUNA_BUILD", RAIZ / "web" / "dist"))
PORTA = 4175
URL = f"http://localhost:{PORTA}"
servico = ServicoLuna()
estado = {"inscricoes": [], "codigos_pedidos": [], "logout": 0}
ENDPOINT = "https://fcm.googleapis.com/fcm/send/aparelho-de-teste"


def servir_build():
    class Silencioso(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *args):
            pass
    socketserver.TCPServer.allow_reuse_address = True
    srv = socketserver.ThreadingTCPServer(("127.0.0.1", PORTA), functools.partial(Silencioso, directory=str(BUILD)))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


CORS = {"Access-Control-Allow-Origin": "*", "Access-Control-Allow-Headers": "Content-Type, Authorization, apikey",
        "Access-Control-Allow-Methods": "GET,POST"}


def responder(route, status, corpo):
    route.fulfill(status=status, headers=CORS, content_type="application/json", body=json.dumps(corpo))


def supabase_auth(route):
    req = route.request
    if req.method == "OPTIONS":
        return route.fulfill(status=204, headers=CORS)
    assert req.headers.get("apikey") == "sb_publishable_teste", "front deve usar só a chave publicável"
    corpo = json.loads(req.post_data or "{}")
    caminho = req.url.split("/auth/v1/", 1)[1]
    if caminho.startswith("otp"):
        assert "redirect_to=" in caminho
        estado["codigos_pedidos"].append(corpo["email"])
        return responder(route, 200, {})
    if caminho == "verify":
        if corpo.get("token") != "123456":
            return responder(route, 403, {"msg": "Token has expired or is invalid"})
        return responder(route, 200, {"access_token": f"tok-{corpo['email']}", "refresh_token": "r1",
                                      "expires_in": 3600, "user": {"email": corpo["email"]}})
    if caminho == "logout":
        estado["logout"] += 1
        return route.fulfill(status=204, headers=CORS)
    raise AssertionError(caminho)


def conta_do(req):
    auth = req.headers.get("authorization", "")
    if not auth:
        return None, None
    token = auth.removeprefix("Bearer ")
    assert token.startswith("tok-"), token
    email = token.removeprefix("tok-")
    return f"u:{email}", email


def api(route):
    req = route.request
    if req.method == "OPTIONS":
        return route.fulfill(status=204, headers=CORS)
    corpo = json.loads(req.post_data or "{}") if req.method == "POST" else {}
    caminho = req.url.split("8000", 1)[1]
    conta, email = conta_do(req)
    if caminho == "/api/sessoes":
        dados = servico.iniciar(corpo.get("sessao_id"), conta)
    elif caminho == "/api/comando":
        dados = servico.comando(corpo["frase"], corpo.get("sessao_id"), None, conta)
    elif caminho == "/api/conta/entrar":
        dados = {"email": email, **servico.entrar(corpo.get("sessao_id"), conta)}
    elif caminho == "/api/push/chave":
        dados = servico.chave_push()
    elif caminho == "/api/push/inscrever":
        estado["inscricoes"].append({**corpo, "conta": conta})
        dados = servico.inscrever_push(corpo.get("sessao_id"), corpo["endpoint"], corpo["keys"]["p256dh"],
                                       corpo["keys"]["auth"], conta)
    elif caminho == "/api/habilidades":
        dados = servico.habilidades()
    else:
        return responder(route, 404, {"detail": "Not Found"})
    responder(route, 200, dados)


# o navegador headless não fala com o FCM: a inscrição devolve um endpoint falso
PUSH_FALSO = """
(() => {
  const chaveP = btoa(String.fromCharCode(4, ...Array(64).fill(7))).replace(/\\+/g,'-').replace(/\\//g,'_').replace(/=+$/,'');
  let atual = null;
  PushManager.prototype.getSubscription = async () => atual;
  PushManager.prototype.subscribe = async (opcoes) => {
    atual = { endpoint: "%s", options: opcoes, unsubscribe: async () => { atual = null; return true; },
              toJSON: () => ({ endpoint: "%s", keys: { p256dh: chaveP, auth: "AAAAAAAAAAAAAAAAAAAAAA" } }) };
    return atual;
  };
  window.speechSynthesis && (window.speechSynthesis.speak = () => {});
})();
""" % (ENDPOINT, ENDPOINT)


def ok(msg):
    print(f"  ✔ {msg}")


def esperar(condicao, segundos=10):
    import time
    limite = time.monotonic() + segundos
    while not condicao():
        assert time.monotonic() < limite, "tempo esgotado esperando condição"
        page.wait_for_timeout(100)


assert (BUILD / "index.html").is_file(), f"build não encontrado em {BUILD}"
srv = servir_build()
with sync_playwright() as p:
    # Chromium completo (headless novo): o "headless shell" padrão não tem PushManager
    nav = p.chromium.launch(executable_path=os.environ.get("CHROME") or None,
                            channel=None if os.environ.get("CHROME") else "chromium")
    ctx = nav.new_context(locale="pt-BR", service_workers="allow")
    ctx.grant_permissions(["notifications"], origin=URL)
    ctx.add_init_script(PUSH_FALSO)
    ctx.route("http://localhost:8000/**", api)
    ctx.route("https://supa.test/**", supabase_auth)
    page = ctx.new_page()
    erros = []
    page.on("pageerror", lambda e: erros.append(str(e)))

    def enviar(frase):
        n = page.locator(".linha-luna").count()
        page.get_by_label("Mensagem para a Luna").fill(frase)
        page.get_by_label("Mensagem para a Luna").press("Enter")
        expect(page.locator(".linha-luna:not(:has(.digitando))")).to_have_count(n + 1, timeout=5000)
        return page.locator(".linha-luna .balao").last.inner_text()

    print("1. lembrete com hora pede notificação e inscreve o aparelho")
    page.goto(URL)
    expect(page.locator(".status-online")).to_be_visible()
    page.evaluate("navigator.serviceWorker.ready")
    resposta = enviar("me lembra de tomar água daqui a 2 horas")
    assert "tomar água" in resposta and ("hoje" in resposta or "amanhã" in resposta), resposta
    esperar(lambda: estado["inscricoes"])
    assert estado["inscricoes"][-1]["endpoint"] == ENDPOINT
    sessao = page.evaluate("localStorage.getItem('luna:sessao')")
    assert repositorio_inscricoes().listar(sessao)[0].endpoint == ENDPOINT
    ok("permissão + inscrição enviada à API, ligada à sessão")

    print("2. notificação chega pelo service worker")
    cdp = ctx.new_cdp_session(page)
    versoes = []
    cdp.on("ServiceWorker.workerRegistrationUpdated", lambda e: versoes.extend(e["registrations"]))
    cdp.send("ServiceWorker.enable")
    registro = page.evaluate("navigator.serviceWorker.ready.then(r => r.scope)")
    page.wait_for_timeout(500)
    reg_id = next(r["registrationId"] for r in versoes if r["scopeURL"] == registro)
    cdp.send("ServiceWorker.deliverPushMessage", {"origin": URL, "registrationId": reg_id, "data": json.dumps(
        {"titulo": "⏰ Lembrete da Luna", "corpo": "tomar água", "tag": "lembrete-1", "url": "/?comando=ver%20lembretes"})})
    notif = []
    for _ in range(40):  # wait_for_function não espera Promises: consulta em laço
        notif = page.evaluate("""async () => (await (await navigator.serviceWorker.ready).getNotifications())
            .map(n => ({titulo: n.title, corpo: n.body, url: n.data.url}))""")
        if notif:
            break
        page.wait_for_timeout(250)
    assert notif == [{"titulo": "⏰ Lembrete da Luna", "corpo": "tomar água", "url": "/?comando=ver%20lembretes"}], notif
    ok("push vira notificação com título, texto e link para os lembretes")

    print("3. login com código")
    page.get_by_role("button", name="Entrar na conta").click()
    page.get_by_label("E-mail").fill("ana@exemplo.com")
    page.get_by_role("button", name="Receber código").click()
    page.get_by_label("Código").fill("000000")
    page.get_by_role("button", name="Entrar", exact=True).click()
    expect(page.locator(".conta-erro")).to_contain_text("Código inválido")
    page.get_by_label("Código").fill("123456")
    page.get_by_role("button", name="Entrar", exact=True).click()
    expect(page.locator(".linha-luna .balao").last).to_contain_text("você entrou como ana@exemplo.com")
    expect(page.locator(".linha-luna .balao").last).to_contain_text("Trouxe 1 lembrete")
    assert estado["codigos_pedidos"] == ["ana@exemplo.com"]
    assert [l.texto for l in repositorio_lembretes().listar("u:ana@exemplo.com")] == ["tomar água"]
    esperar(lambda: estado["inscricoes"][-1]["conta"] == "u:ana@exemplo.com")  # aparelho passou para a conta
    ok("código errado recusado; certo entra, traz o lembrete e o aparelho para a conta")

    print("4. outro aparelho logado vê os mesmos lembretes")
    outro = nav.new_context(locale="pt-BR")
    outro.add_init_script(PUSH_FALSO)
    outro.route("http://localhost:8000/**", api)
    outro.route("https://supa.test/**", supabase_auth)
    pagina2 = outro.new_page()
    pagina2.goto(URL + "/#access_token=tok-ana@exemplo.com&refresh_token=r2&expires_in=3600&token_type=bearer")
    expect(pagina2.locator(".linha-luna .balao").last).to_contain_text("você entrou como ana@exemplo.com")
    assert "access_token" not in pagina2.url
    page = pagina2
    assert "tomar água" in enviar("ver lembretes")
    ok("login pelo link do e-mail e lembretes sincronizados")

    print("5. sair")
    page.get_by_role("button", name="Conta: ana@exemplo.com").click()
    page.get_by_role("button", name="Sair").click()
    expect(page.locator(".linha-luna .balao").last).to_contain_text("Você saiu da conta")
    assert "tomar água" not in enviar("ver lembretes")
    assert estado["logout"] == 1
    assert page.evaluate("localStorage.getItem('luna:conta')") is None
    ok("logout volta a ser anônimo e revoga o token")
    outro.close()

    print("6. sem permissão ainda: botão pede no toque")
    novo = nav.new_context(locale="pt-BR", service_workers="allow")  # permissão "default"
    novo.add_init_script(PUSH_FALSO)
    novo.route("http://localhost:8000/**", api)
    novo.route("https://supa.test/**", supabase_auth)
    page = novo.new_page()
    page.goto(URL)
    expect(page.locator(".status-online")).to_be_visible()
    enviar("me lembra de alongar daqui a 30 minutos")
    botao = page.get_by_role("button", name="Ativar notificações")
    expect(botao).to_be_visible()
    novo.grant_permissions(["notifications"], origin=URL)
    n = len(estado["inscricoes"])
    botao.click()
    esperar(lambda: len(estado["inscricoes"]) > n)
    expect(page.locator(".linha-luna .balao").last).to_contain_text("Notificações ativadas")
    expect(botao).to_have_count(0)
    ok("o pedido de permissão sai de um toque no botão (exigência dos navegadores)")
    novo.close()

    nav.close()
    srv.shutdown()
    assert not erros, erros
    print("\nCONTA E AVISOS OK")
