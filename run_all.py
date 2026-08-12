"""
Runs everything in one shot:
  1. Loads papers/startups/products directly from the scraper JSON files
     (no LLM, always works, instant) - so the dashboard has this data
     even if Gemini/Groq are completely rate-limited.
  2. Then runs the main LLM-based pipeline for news/jobs.

If step 1 finds no JSON files yet (you haven't run the scrapers), it
just skips them and prints a note - it will not stop you from running
the main pipeline.
"""
import subprocess
import sys
from pathlib import Path

def run(cmd, label):
    print(f"\n{'='*60}\n{label}\n{'='*60}")
    result = subprocess.run(cmd, shell=False)
    if result.returncode != 0:
        print(f"[warning] '{label}' exited with code {result.returncode} - continuing anyway")

def main():
    scraper_files = ["papers_output.json", "startups_output.json", "products_output.json"]
    have_any = any(Path(f).exists() for f in scraper_files)

    if have_any:
        run([sys.executable, "load_direct_data.py"], "Step 1: Loading papers/startups/products (no LLM needed)")
    else:
        print("\n[skip] No scraper JSON files found yet (papers_output.json etc).")
        print("       Run arxiv_scraper.py / startups_scraper.py / products_scraper.py first")
        print("       if you want that data. Continuing to the main pipeline now.")

    run([sys.executable, "-m", "src.main", "run"], "Step 2: Running main pipeline (news/jobs via LLM)")

    print("\nAll done. Start the dashboard with: python scripts\\serve_dashboard.py")

if __name__ == "__main__":
    main()
