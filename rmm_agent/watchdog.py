import os
import sys
import time
import subprocess
import logging

logging.basicConfig(level=logging.INFO, format='%(asctime)s - watchdog - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

def wait_for_pid(pid: int, timeout: int = 30):
    """Waits for a process with the given PID to exit."""
    start_time = time.time()
    if sys.platform == "win32":
        import ctypes
        PROCESS_QUERY_INFORMATION = 0x0400
        PROCESS_VM_READ = 0x0010
        handle = ctypes.windll.kernel32.OpenProcess(PROCESS_QUERY_INFORMATION | PROCESS_VM_READ, False, pid)
        if handle:
            while time.time() - start_time < timeout:
                exit_code = ctypes.c_ulong()
                ctypes.windll.kernel32.GetExitCodeProcess(handle, ctypes.byref(exit_code))
                if exit_code.value != 259: # STILL_ACTIVE
                    ctypes.windll.kernel32.CloseHandle(handle)
                    return True
                time.sleep(1)
            ctypes.windll.kernel32.CloseHandle(handle)
        return False
    else:
        while time.time() - start_time < timeout:
            try:
                os.kill(pid, 0)
                time.sleep(1)
            except OSError:
                return True
        return False

def write_active_partition(base_dir: str, partition_name: str):
    path = os.path.join(base_dir, "active_partition.txt")
    with open(path, "w") as f:
        f.write(partition_name)

def main():
    if len(sys.argv) < 4:
        logger.error("Usage: watchdog.py <old_partition> <new_partition> <old_pid>")
        sys.exit(1)

    old_partition = sys.argv[1]
    new_partition = sys.argv[2]
    old_pid = int(sys.argv[3])
    
    base_dir = os.path.dirname(os.path.abspath(__file__))
    
    logger.info(f"Watchdog started. Waiting for old agent (PID {old_pid}) to exit...")
    if not wait_for_pid(old_pid):
        logger.warning(f"Old agent (PID {old_pid}) did not exit gracefully. Forcing kill.")
        try:
            if sys.platform == "win32":
                subprocess.run(["taskkill", "/F", "/PID", str(old_pid)], check=False)
            else:
                os.kill(old_pid, 9)
        except Exception as e:
            logger.error(f"Failed to kill old agent: {e}")

    # Start new partition
    is_frozen = getattr(sys, 'frozen', False)
    if is_frozen:
        new_agent_bin = os.path.join(base_dir, new_partition, "rmm_agent.exe")
        logger.info(f"Starting new agent binary from {new_agent_bin}...")
        try:
            new_process = subprocess.Popen([new_agent_bin], creationflags=subprocess.CREATE_NEW_CONSOLE if sys.platform == "win32" else 0)
        except Exception as e:
            logger.error(f"Failed to start new agent binary: {e}")
            # Rollback logic
            old_agent_bin = os.path.join(base_dir, old_partition, "rmm_agent.exe")
            logger.info(f"Starting old agent binary from {old_agent_bin}...")
            subprocess.Popen([old_agent_bin], creationflags=subprocess.CREATE_NEW_CONSOLE if sys.platform == "win32" else 0)
            sys.exit(1)
    else:
        new_agent_script = os.path.join(base_dir, new_partition, "agent.py")
        logger.info(f"Starting new agent script from {new_agent_script}...")
        new_process = subprocess.Popen([sys.executable, new_agent_script])
    
    try:
        # Wait 15 seconds to see if it crashes (e.g. syntax error or immediate failure)
        time.sleep(15)
        
        if new_process.poll() is not None:
            # Process crashed
            exit_code = new_process.returncode
            logger.error(f"New agent crashed with exit code {exit_code}. Initiating ROLLBACK.")
            
            if is_frozen:
                old_agent_bin = os.path.join(base_dir, old_partition, "rmm_agent.exe")
                logger.info(f"Rolling back to old agent binary: {old_agent_bin}...")
                subprocess.Popen([old_agent_bin], creationflags=subprocess.CREATE_NEW_CONSOLE if sys.platform == "win32" else 0)
            else:
                old_agent_script = os.path.join(base_dir, old_partition, "agent.py")
                logger.info(f"Rolling back to old agent script: {old_agent_script}...")
                subprocess.Popen([sys.executable, old_agent_script])
            sys.exit(1)
            
        else:
            logger.info("New agent is stable. Committing update.")
            write_active_partition(base_dir, new_partition)
            sys.exit(0)
            
    except Exception as e:
        logger.error(f"Watchdog encountered critical error: {e}")
        sys.exit(1)

if __name__ == "__main__":
    main()
