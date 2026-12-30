"""Text shown to people (terminal and windows). Text for agents stays in English, in the other modules."""
import locale
import os

LANGS = {"en": "English", "pt": "Português", "es": "Español"}

T = {
    "language": ("Language", "Idioma", "Idioma"),
    "env": ("Environment type: hml (staging) or prd (production)", "Tipo de ambiente: hml (homologação) ou prd (produção)",
            "Tipo de entorno: hml (homologación) o prd (producción)"),
    "url": ("REST address, e.g. https://server:port/rest", "Endereço do REST, ex.: https://servidor:porta/rest",
            "Dirección del REST, ej.: https://servidor:puerto/rest"),
    "user": ("Protheus user", "Usuário do Protheus", "Usuario de Protheus"),
    "password": ("Password", "Senha", "Contraseña"),
    "invalid": ("Invalid value.", "Valor inválido.", "Valor no válido."),
    "yes": ("y", "s", "s"),
    "http": ("This address is not HTTPS: user and password travel unprotected on the network. Continue?",
             "Este endereço não é HTTPS: usuário e senha trafegam sem proteção na rede. Continuar?",
             "Esta dirección no es HTTPS: usuario y contraseña viajan sin protección en la red. ¿Continuar?"),
    "cert": ("The server certificate is not trusted ({why}).\nSHA-256: {fp}\nCompare it with the certificate on the server. Trust it from now on?",
             "O certificado do servidor não é confiável ({why}).\nSHA-256: {fp}\nCompare com o certificado do servidor. Confiar nele a partir de agora?",
             "El certificado del servidor no es confiable ({why}).\nSHA-256: {fp}\nCompárelo con el del servidor. ¿Confiar en él a partir de ahora?"),
    "testing": ("Testing the connection...", "Testando a conexão...", "Probando la conexión..."),
    "ok": ("Connected as {user}. Database: {db}. Grids: {n}.", "Conectado como {user}. Banco: {db}. Grades: {n}.",
           "Conectado como {user}. Base: {db}. Grillas: {n}."),
    "saved": ("Saved. Default environment: {env}.", "Salvo. Ambiente padrão: {env}.", "Guardado. Entorno predeterminado: {env}."),
    "saved_untested": ("Saved, but the connection test failed:", "Salvo, mas o teste de conexão falhou:", "Guardado, pero la prueba de conexión falló:"),
    "rejected": ("Protheus rejected this login. Nothing was saved.", "O Protheus recusou esse login. Nada foi salvo.",
                 "Protheus rechazó ese acceso. No se guardó nada."),
    "cancelled": ("Cancelled. Nothing was saved.", "Cancelado. Nada foi salvo.", "Cancelado. No se guardó nada."),
    "plain_store": ("Note: this system has no DPAPI. The password is stored in {path}, readable only by your user but not encrypted.",
                    "Atenção: este sistema não tem DPAPI. A senha fica em {path}, legível só pelo seu usuário, mas sem criptografia.",
                    "Atención: este sistema no tiene DPAPI. La contraseña queda en {path}, legible solo por su usuario, pero sin cifrar."),
    "logout": ("Login removed: {env}.", "Login removido: {env}.", "Acceso eliminado: {env}."),
    "installed": ("{agent}: registered. Open a new session to use it.", "{agent}: registrado. Abra uma sessão nova para usar.",
                  "{agent}: registrado. Abra una sesión nueva para usarlo."),
    "not_found": ("{agent}: not found on this computer.", "{agent}: não encontrado neste computador.", "{agent}: no encontrado en este equipo."),
    "cancel": ("Cancel", "Cancelar", "Cancelar"),
    "esc": ("Esc or closing the window cancels", "Esc ou fechar a janela cancela", "Esc o cerrar la ventana cancela"),
    "login_message": ("Grid Builder - {env}: PROTHEUS user and password for {url}. They are stored encrypted (DPAPI) in your Windows.",
                      "Grid Builder - {env}: usuário e senha do PROTHEUS para {url}. Ficam salvos com criptografia (DPAPI) no seu Windows.",
                      "Grid Builder - {env}: usuario y contraseña de PROTHEUS para {url}. Se guardan cifrados (DPAPI) en su Windows."),
    "login_rejected": ("LOGIN REJECTED. ", "LOGIN RECUSADO. ", "ACCESO RECHAZADO. "),
    "login_window": ("Enter user and password in the Windows sign-in window...", "Informe usuário e senha na tela de login do Windows...",
                     "Ingrese usuario y contraseña en la ventana de Windows..."),
    "change_login": ("Change the stored user and password ({user})?", "Trocar o usuário e a senha salvos ({user})?", "¿Cambiar el usuario y la contraseña guardados ({user})?"),
    "confirm_title": ("Grid Builder - authorization", "Grid Builder - autorização", "Grid Builder - autorización"),
    "hml": ("STAGING", "HOMOLOGAÇÃO", "HOMOLOGACIÓN"),
    "prd": ("PRODUCTION", "PRODUÇÃO", "PRODUCCIÓN"),
    "do_delete": ("Delete grid", "Excluir grade", "Eliminar grilla"),
    "do_create": ("Create grid", "Criar grade", "Crear grilla"),
    "do_update": ("Replace grid", "Substituir grade", "Reemplazar grilla"),
    "do_permissions": ("Change permissions", "Alterar permissões", "Cambiar permisos"),
    "do_hide": ("Hide grid", "Ocultar grade", "Ocultar grilla"),
    "do_show": ("Show grid", "Exibir grade", "Mostrar grilla"),
    "grid": ("Grid", "Grade", "Grilla"),
    "reason": ("Reason", "Motivo", "Motivo"),
    "groups": ("Groups with access", "Grupos com acesso", "Grupos con acceso"),
    "new_groups": ("Groups after the change", "Grupos após a mudança", "Grupos tras el cambio"),
    "everyone": ("ALL users", "TODOS os usuários", "TODOS los usuarios"),
    "broken": ("Links that will break", "Links que vão quebrar", "Enlaces que se romperán"),
    "none": ("none", "nenhum", "ninguno"),
    "undo": ("How to undo", "Como desfazer", "Cómo deshacer"),
    "undo_backup": ("Import the copy {path}", "Importar a cópia {path}", "Importar la copia {path}"),
    "undo_none": ("No copy: the stored configuration is invalid", "Sem cópia: a configuração gravada é inválida", "Sin copia: la configuración guardada no es válida"),
    "why": ("Why you are asked", "Por que perguntar", "Por qué se pregunta"),
    "why_prd": ("Every change in production needs your approval", "Toda alteração em produção precisa da sua autorização", "Todo cambio en producción necesita su autorización"),
    "why_old": ("Not created by the agent in this session", "Não foi criada pelo agente nesta sessão", "No fue creada por el agente en esta sesión"),
    "why_changed": ("Changed by someone else after the agent created it", "Alterada por outra pessoa depois de criada pelo agente", "Modificada por otra persona después de que el agente la creó"),
}


def detect():
    for v in (os.environ.get("LC_ALL"), os.environ.get("LC_MESSAGES"), os.environ.get("LANG"), locale.getlocale()[0]):
        code = (v or "")[:2].lower()
        if code in LANGS or code in ("po", "sp"):  # Windows: "Portuguese_Brazil", "Spanish_Spain"
            return {"po": "pt", "sp": "es"}.get(code, code)
    return "en"


def tr(lang, key, **kw):
    return T[key][{"en": 0, "pt": 1, "es": 2}.get(lang, 0)].format(**kw)
