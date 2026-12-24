import os

from ..config import API_KEY, BASE_DIR

DATA_DIR = BASE_DIR / "dados" / "clientes"

LINKSSH_PAYMENT_BASE_URL = os.getenv(
    "LINKSSH_PAYMENT_BASE_URL",
    "https://painel.linksshbrasil.com.br/public",
).rstrip("/")
LINKSSH_PAYMENT_REF = os.getenv("LINKSSH_PAYMENT_REF", "").strip()
LINKSSH_PAYMENT_BYID = os.getenv("LINKSSH_PAYMENT_BYID", "").strip()
LINKSSH_PAYMENT_TIMEOUT = float(os.getenv("LINKSSH_PAYMENT_TIMEOUT", "15"))
CENTRAL_PLANO_PREPARACAO = int(os.getenv("CENTRAL_PLANO_PREPARACAO", "585"))
CENTRAL_PLANO_PARTE2_PRIMEIRA = int(os.getenv("CENTRAL_PLANO_PARTE2_PRIMEIRA", "583"))
CENTRAL_PLANO_PARTE2_RECOMPRA = int(os.getenv("CENTRAL_PLANO_PARTE2_RECOMPRA", "584"))
CENTRAL_ADMIN_TOKEN = os.getenv("CENTRAL_ADMIN_TOKEN", "").strip()
CENTRAL_THROTTLE_CRIAR_POR_IP_MIN = int(os.getenv("CENTRAL_THROTTLE_CRIAR_POR_IP_MIN", "10"))
CENTRAL_THROTTLE_CRIAR_POR_SERIAL_HORA = int(
    os.getenv("CENTRAL_THROTTLE_CRIAR_POR_SERIAL_HORA", "4")
)
CENTRAL_THROTTLE_CRIAR_POR_IP_HORA = int(
    os.getenv("CENTRAL_THROTTLE_CRIAR_POR_IP_HORA", "12")
)
CENTRAL_THROTTLE_STATUS_POR_IP_MIN = int(
    os.getenv("CENTRAL_THROTTLE_STATUS_POR_IP_MIN", "120")
)
CENTRAL_THROTTLE_STATUS_POR_PAGAMENTO_MIN = int(
    os.getenv("CENTRAL_THROTTLE_STATUS_POR_PAGAMENTO_MIN", "40")
)
CENTRAL_TRUST_PROXY = os.getenv("CENTRAL_TRUST_PROXY", "").strip().lower() in {
    "1",
    "true",
    "sim",
    "yes",
}
# Lista opcional de IPs de proxy confiaveis (separados por virgula). Se vazia, com
# CENTRAL_TRUST_PROXY=true o X-Forwarded-For e aceito de qualquer origem (use so
# quando o servico nao estiver exposto diretamente).
CENTRAL_TRUSTED_PROXIES = [
    p.strip()
    for p in os.getenv("CENTRAL_TRUSTED_PROXIES", "").split(",")
    if p.strip()
]
