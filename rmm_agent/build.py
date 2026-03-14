import os
import sys
import subprocess
import shutil

def main():
    base_dir = os.path.dirname(os.path.abspath(__file__))
    dist_dir = os.path.join(base_dir, "dist")
    
    if os.path.exists(dist_dir):
        shutil.rmtree(dist_dir)
        
    print("Building RMM Agent with PyInstaller...")
    
    # We build the agent as a single directory (not onefile) so OTA updater can just replace files
    # or we can build as onefile. For OTA A/B partition, standard folder is cleaner but 
    # one-file is easier for initial deployment. We will use --onedir for easier partitions update
    
    cmd = [
        sys.executable, "-m", "PyInstaller",
        "--name", "rmm_agent",
        "--noconfirm",
        "--clean",
        "--noconsole",
        "--hide-console", "hide-early",
        os.path.join(base_dir, "agent.py")
    ]
    
    # Also compile watchdog
    cmd_watchdog = [
        sys.executable, "-m", "PyInstaller",
        "--name", "watchdog",
        "--noconfirm",
        "--clean",
        "--noconsole",
        "--hide-console", "hide-early",
        os.path.join(base_dir, "watchdog.py")
    ]
    
    print(f"Running: {' '.join(cmd)}")
    subprocess.run(cmd, check=True)
    
    print(f"Running watchdog build: {' '.join(cmd_watchdog)}")
    subprocess.run(cmd_watchdog, check=True)
    
    print("\n--- Build Complete ---")
    print(f"Agent executable is located at: {os.path.join(dist_dir, 'rmm_agent', 'rmm_agent.exe')}")
    print(f"Watchdog executable is located at: {os.path.join(dist_dir, 'watchdog', 'watchdog.exe')}")

if __name__ == "__main__":
    main()
