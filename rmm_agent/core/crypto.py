import os
from cryptography import x509
from cryptography.x509.oid import NameOID
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives import serialization

KEY_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "certs")

def ensure_key_dir():
    if not os.path.exists(KEY_DIR):
        os.makedirs(KEY_DIR, mode=0o700)

def generate_csr(hostname: str) -> str:
    ensure_key_dir()
    
    # Generate private key for the agent
    private_key = rsa.generate_private_key(
        public_exponent=65537,
        key_size=2048,
    )

    # Save private key
    key_path = os.path.join(KEY_DIR, "client.key")
    with open(key_path, "wb") as f:
        f.write(private_key.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.TraditionalOpenSSL,
            encryption_algorithm=serialization.NoEncryption()
        ))

    # Generate CSR
    csr = x509.CertificateSigningRequestBuilder().subject_name(x509.Name([
        x509.NameAttribute(NameOID.STATE_OR_PROVINCE_NAME, "Agent"),
        x509.NameAttribute(NameOID.ORGANIZATION_NAME, "Service Support RMM"),
        x509.NameAttribute(NameOID.COMMON_NAME, hostname),
    ])).sign(private_key, hashes.SHA256())

    return csr.public_bytes(serialization.Encoding.PEM).decode("utf-8")

def save_certificates(client_cert_pem: str, ca_cert_pem: str):
    ensure_key_dir()
    with open(os.path.join(KEY_DIR, "client.crt"), "w") as f:
        f.write(client_cert_pem)
    with open(os.path.join(KEY_DIR, "ca.crt"), "w") as f:
        f.write(ca_cert_pem)

def get_ssl_context():
    import ssl
    client_cert = os.path.join(KEY_DIR, "client.crt")
    client_key = os.path.join(KEY_DIR, "client.key")
    ca_cert = os.path.join(KEY_DIR, "ca.crt")
    
    if not os.path.exists(client_cert) or not os.path.exists(client_key):
        return None
        
    ssl_context = ssl.create_default_context(ssl.Purpose.SERVER_AUTH, cafile=ca_cert)
    ssl_context.load_cert_chain(certfile=client_cert, keyfile=client_key)
    # Require the server's certificate to be verified against the loaded CA
    ssl_context.verify_mode = ssl.CERT_REQUIRED
    return ssl_context
