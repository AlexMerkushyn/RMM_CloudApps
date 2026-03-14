import os
import datetime
from cryptography import x509
from cryptography.x509.oid import NameOID
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives import serialization

# Define the paths for the internal CA
CA_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "rmm_ca")
CA_CERT_PATH = os.path.join(CA_DIR, "ca.crt")
CA_KEY_PATH = os.path.join(CA_DIR, "ca.key")

def ensure_ca_exists():
    """Generates the Root CA key and certificate if they don't exist."""
    if not os.path.exists(CA_DIR):
        os.makedirs(CA_DIR, mode=0o700)
        
    if os.path.exists(CA_CERT_PATH) and os.path.exists(CA_KEY_PATH):
        return

    # Generate CA private key
    private_key = rsa.generate_private_key(
        public_exponent=65537,
        key_size=4096,
    )

    # Generate CA certificate
    subject = issuer = x509.Name([
        x509.NameAttribute(NameOID.COUNTRY_NAME, "IL"),
        x509.NameAttribute(NameOID.STATE_OR_PROVINCE_NAME, "Center"),
        x509.NameAttribute(NameOID.LOCALITY_NAME, "Tel Aviv"),
        x509.NameAttribute(NameOID.ORGANIZATION_NAME, "Service Support RMM"),
        x509.NameAttribute(NameOID.COMMON_NAME, "Service Support Root CA"),
    ])
    
    cert = x509.CertificateBuilder().subject_name(
        subject
    ).issuer_name(
        issuer
    ).public_key(
        private_key.public_key()
    ).serial_number(
        x509.random_serial_number()
    ).not_valid_before(
        datetime.datetime.utcnow()
    ).not_valid_after(
        # Valid for 10 years
        datetime.datetime.utcnow() + datetime.timedelta(days=3650)
    ).add_extension(
        x509.BasicConstraints(ca=True, path_length=None), critical=True,
    ).sign(private_key, hashes.SHA256())

    # Write CA key
    with open(CA_KEY_PATH, "wb") as f:
        f.write(private_key.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.TraditionalOpenSSL,
            encryption_algorithm=serialization.NoEncryption()
        ))
        
    # Write CA cert
    with open(CA_CERT_PATH, "wb") as f:
        f.write(cert.public_bytes(serialization.Encoding.PEM))

def load_ca():
    """Loads the CA private key and certificate."""
    ensure_ca_exists()
    with open(CA_KEY_PATH, "rb") as f:
        ca_private_key = serialization.load_pem_private_key(
            f.read(),
            password=None,
        )
    with open(CA_CERT_PATH, "rb") as f:
        ca_cert = x509.load_pem_x509_certificate(f.read())
        
    return ca_private_key, ca_cert

def sign_agent_csr(csr_pem: str, device_id: str, days_valid: int = 365) -> str:
    """Signs a CSR coming from an RMM Agent and returns the signed certificate in PEM format."""
    ca_private_key, ca_cert = load_ca()
    
    csr = x509.load_pem_x509_csr(csr_pem.encode("utf-8"))
    
    # Ensure the CSR is signed by the matching private key
    if not csr.is_signature_valid:
        raise ValueError("Invalid CSR signature")

    cert = x509.CertificateBuilder().subject_name(
        csr.subject
    ).issuer_name(
        ca_cert.subject
    ).public_key(
        csr.public_key()
    ).serial_number(
        x509.random_serial_number()
    ).not_valid_before(
        datetime.datetime.utcnow()
    ).not_valid_after(
        datetime.datetime.utcnow() + datetime.timedelta(days=days_valid)
    ).add_extension(
        x509.BasicConstraints(ca=False, path_length=None), critical=True,
    ).add_extension(
        x509.SubjectAlternativeName([x509.DNSName(device_id)]), critical=False,
    ).sign(ca_private_key, hashes.SHA256())

    return cert.public_bytes(serialization.Encoding.PEM).decode("utf-8")

# Initialize CA immediately when module loads
ensure_ca_exists()
