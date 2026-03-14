import platform
import logging
import asyncio

logger = logging.getLogger(__name__)

# To interact with Windows Update Agent natively we need pywin32, specifically win32com.client
# If win32com is not available, we can fallback to powershell.

def get_missing_patches():
    """Uses PowerShell to query missing updates (PSWindowsUpdate module or WUA Object)."""
    if platform.system() != 'Windows':
        logger.warning("Patch management is only supported on Windows.")
        return []
        
    logger.info("Scanning for missing Windows Updates...")
    
    # We can use a pure PowerShell script leveraging the COM object so we don't strictly require pywin32
    ps_script = """
    $Session = New-Object -ComObject "Microsoft.Update.Session"
    $Searcher = $Session.CreateUpdateSearcher()
    # 0 = not installed, 1 = not hidden
    $Result = $Searcher.Search("IsInstalled=0 and IsHidden=0")
    
    $updates = @()
    foreach ($update in $Result.Updates) {
        $updates += [PSCustomObject]@{
            Title = $update.Title
            Description = $update.Description
            KBArticleIDs = $update.KBArticleIDs -join ','
            IsDownloaded = $update.IsDownloaded
        }
    }
    $updates | ConvertTo-Json -Compress
    """
    
    import subprocess
    import json
    
    try:
        # Run PS script without loading profile for speed
        process = subprocess.Popen(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", ps_script],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            creationflags=subprocess.CREATE_NO_WINDOW
        )
        stdout, stderr = process.communicate()
        
        if process.returncode != 0:
            logger.error(f"Failed to query updates: {stderr.decode('utf-8', errors='ignore')}")
            return []
            
        output = str(stdout.decode('utf-8', errors='ignore')).strip()
        if not output:
            return []
            
        # Parse JSON
        updates = json.loads(output)
        
        # If single object returned, wrap in list
        if isinstance(updates, dict):
            updates = [updates]
            
        return updates
    except Exception as e:
        logger.error(f"Exception during update scan: {e}")
        return []

async def install_patches():
    """
    Kicks off an async installation of all critical missing updates.
    Returns status or Job ID.
    WARNING: Highly intensive, triggers UAC or requires SYSTEM. 
    """
    if platform.system() != 'Windows':
        return {"status": "error", "message": "Only supported on Windows"}
        
    sh_script = """
    $Session = New-Object -ComObject Microsoft.Update.Session
    $Searcher = $Session.CreateUpdateSearcher()
    $Result = $Searcher.Search("IsInstalled=0 and IsHidden=0")
    
    if ($Result.Updates.Count -eq 0) {
        Write-Output "No updates pending."
        exit 0
    }
    
    $Downloader = $Session.CreateUpdateDownloader()
    $Downloader.Updates = $Result.Updates
    $Downloader.Download()
    
    $Installer = $Session.CreateUpdateInstaller()
    $Installer.Updates = $Result.Updates
    $InstallationResult = $Installer.Install()
    
    Write-Output "Installation Result: $($InstallationResult.ResultCode)"
    """
    
    logger.info("Initiating critical patch installation...")
    # This is better done in an executor to not block the asyncio loop
    loop = asyncio.get_running_loop()
    
    def _run():
        import subprocess
        process = subprocess.Popen(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", sh_script],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            creationflags=subprocess.CREATE_NO_WINDOW
        )
        stdout, _ = process.communicate()
        return stdout.decode('utf-8', errors='ignore')
        
    result_text = await loop.run_in_executor(None, _run)
    logger.info(f"Patch installation completed: {result_text}")
    return {"status": "success", "message": result_text}

