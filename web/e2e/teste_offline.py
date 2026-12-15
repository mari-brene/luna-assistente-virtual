"""
Teste no Chrome do que o site oferece ao APK: não ser instalável pelo navegador,
service worker ativo, assetlinks.json, abertura offline e comando pela URL.

Como rodar (na raiz do repositório):
    cd web && npm run build && cd ..
    python web/e2e/teste_offline.py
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
os.environ["LUNA_DB"] = str(Path(tempfile.mkdtemp()) / "pwa.db")

from playwright.sync_api import expect, sync_playwright  # noqa: E402

from luna.web.servico import ServicoLuna  # noqa: E402

BUILD = Path(os.environ.get("LUNA_BUILD", RAIZ / "web" / "dist"))
PORTA = 4173
servico = ServicoLuna()
sem_rede = {"ativo": False}


def servir_build():
    """Servidor HTTP de verdade (o service worker não funciona com page.route)."""
    class Silencioso(http.server.SimpleHTTPRequestHandler):
        extensions_map = {**http.server.SimpleHTTPRequestHandler.extensions_map,
                          ".webmanifest": "application/manifest+json", ".js": "text/javascript"}

        def log_message(self, *args):
            pass
    socketserver.TCPServer.allow_reuse_address = True
    servidor = socketserver.ThreadingTCPServer(("127.0.0.1", PORTA), functools.partial(Silencioso, directory=str(BUILD)))
    threading.Thread(target=servidor.serve_forever, daemon=True).start()
    return servidor


def api(route):
    if sem_rede["ativo"]:  # page.route responde mesmo "offline"; aqui a API cai junto
        return route.abort("internetdisconnected")
    req = route.request
    cors = {"Access-Control-Allow-Origin": "*", "Access-Control-Allow-Headers": "Content-Type"}
    if req.method == "OPTIONS":
        return route.fulfill(status=204, headers={**cors, "Access-Control-Allow-Methods": "GET,POST"})
    corpo = json.loads(req.post_data or "{}") if req.method == "POST" else {}
    caminho = req.url.split("8000", 1)[1]
    if caminho == "/api/sessoes":
        dados = servico.iniciar(corpo.get("sessao_id"))
    elif caminho == "/api/comando":
        dados = servico.comando(corpo.get("frase", ""), corpo.get("sessao_id"))
    else:
        dados = servico.habilidades()
    route.fulfill(status=200, headers=cors, content_type="application/json", body=json.dumps(dados))


def ok(msg):
    print(f"  ✔ {msg}")


assert (BUILD / "index.html").is_file(), f"build não encontrado em {BUILD}"
servidor = servir_build()
URL = f"http://localhost:{PORTA}"  # localhost conta como contexto seguro

with sync_playwright() as p:
    nav = p.chromium.launch(executable_path=os.environ.get("CHROME") or None)
    ctx = nav.new_context(locale="pt-BR", service_workers="allow")
    ctx.add_init_script("window.speechSynthesis && (window.speechSynthesis.speak = () => {});")
    ctx.route("http://localhost:8000/**", api)
    page = ctx.new_page()
    erros = []
    page.on("pageerror", lambda e: erros.append(str(e)))

    print("1. site não é instalável pelo navegador (o app é o APK)")
    page.goto(URL)
    expect(page.locator(".status-online")).to_be_visible()
    assert page.locator("link[rel=manifest]").count() == 0
    assert page.locator(".instalar").count() == 0
    assert page.request.get(URL + "/manifest.webmanifest").status == 404
    cdp = ctx.new_cdp_session(page)
    assert not cdp.send("Page.getAppManifest").get("url"), "não deveria haver manifesto"
    ok("sem manifesto e sem botão Instalar")

    print("2. service worker")
    escopo = page.evaluate("navigator.serviceWorker.ready.then(r => r.scope)")
    assert escopo == URL + "/", escopo
    page.reload()
    expect(page.locator(".status-online")).to_be_visible()
    assert page.evaluate("!!navigator.serviceWorker.controller"), "SW não controla a página"
    ok(f"ativo e controlando a página (escopo {escopo})")

    print("3. vínculo com o app Android")
    vinculo = page.request.get(URL + "/.well-known/assetlinks.json").json()
    alvo = vinculo[0]["target"]
    assert alvo["package_name"] == "io.github.maribrene.luna" and len(alvo["sha256_cert_fingerprints"][0]) == 95
    page.goto(URL + "/?origem=android")
    expect(page.locator(".status-online")).to_be_visible()
    assert "origem=" not in page.url
    ok("assetlinks.json publicado e ?origem=android some da URL")

    print("4. abre sem internet")
    ctx.set_offline(True)
    sem_rede["ativo"] = True
    page.reload()
    expect(page.locator("h1", has_text="Luna")).to_be_visible()
    expect(page.locator(".aviso-erro")).to_be_visible()  # app abre; só a API fica offline
    ctx.set_offline(False)
    sem_rede["ativo"] = False
    page.get_by_role("button", name="Tentar de novo").click()
    expect(page.locator(".status-online")).to_be_visible()
    ok("interface abre offline (do cache) e reconecta quando a rede volta")

    print("5. comando pela URL")
    page.goto(URL + "/?comando=ver%20lembretes")
    expect(page.locator(".linha-voce").last).to_contain_text("ver lembretes")
    assert "comando=" not in page.url
    ok("?comando= executa e limpa a URL")

    print("6. API nunca é cacheada")
    cacheadas = page.evaluate("""async () => {
        const nomes = await caches.keys(); const urls = [];
        for (const n of nomes) for (const r of await (await caches.open(n)).keys()) urls.push(r.url);
        return urls; }""")
    assert cacheadas and not any("8000" in u or "/api/" in u for u in cacheadas), cacheadas
    ok(f"{len(cacheadas)} arquivos do app no cache, nenhuma resposta da API")

    nav.close()
    servidor.shutdown()
    assert not erros, erros
    print("\nOFFLINE OK")
