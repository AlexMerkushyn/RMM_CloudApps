import platform
import logging

try:
    import winreg
except ImportError:
    winreg = None

logger = logging.getLogger(__name__)

def get_installed_software():
    """Reads installed software from the Windows Registry."""
    if platform.system() != 'Windows' or not winreg:
        logger.warning("Software inventory is only supported on Windows.")
        return []

    software_list = []
    
    # We need to check both 32-bit and 64-bit registry paths
    paths = [
        r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall",
        r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall"
    ]
    
    for path in paths:
        try:
            key = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, path, 0, winreg.KEY_READ)
            for i in range(winreg.QueryInfoKey(key)[0]):
                try:
                    subkey_name = winreg.EnumKey(key, i)
                    subkey = winreg.OpenKey(key, subkey_name)
                    
                    try:
                        name, _ = winreg.QueryValueEx(subkey, "DisplayName")
                    except OSError:
                        continue # Skip hidden/system components without DisplayName
                        
                    try:
                        version, _ = winreg.QueryValueEx(subkey, "DisplayVersion")
                    except OSError:
                        version = "Unknown"
                        
                    try:
                        publisher, _ = winreg.QueryValueEx(subkey, "Publisher")
                    except OSError:
                        publisher = "Unknown"
                        
                    try:
                        install_date, _ = winreg.QueryValueEx(subkey, "InstallDate")
                    except OSError:
                        install_date = None
                        
                    software_list.append({
                        "name": name,
                        "version": version,
                        "publisher": publisher,
                        "install_date": install_date
                    })
                except OSError as e:
                    continue
        except OSError as e:
            logger.error(f"Failed to access registry path {path}: {e}")
            
    # Deduplicate based on name and version
    unique_software = []
    seen = set()
    for item in software_list:
        identifier = f"{item['name']}_{item['version']}"
        if identifier not in seen:
            seen.add(identifier)
            unique_software.append(item)
            
    return sorted(unique_software, key=lambda x: x['name'].lower())
