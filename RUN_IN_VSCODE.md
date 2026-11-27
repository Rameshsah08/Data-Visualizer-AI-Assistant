# Run AI_Data_assistant in VS Code

1. Install: Python 3.11+ (python.org), VS Code, the VS Code "Python" extension, and Ollama (ollama.com).
2. VS Code: File > Open Folder > choose `AI_Data_assistant`.
3. Terminal > New Terminal, then create a virtual environment:
   - Mac/Linux: `python3 -m venv .venv && source .venv/bin/activate`
   - Windows (PowerShell): `py -m venv .venv` then `.venv\Scripts\Activate.ps1`
   If VS Code asks to use the new environment, click Yes.
4. Install the libraries: `pip install -r requirements.txt`
5. Start the AI model (second terminal): `ollama pull qwen2.5:3b` (first time only). Ollama keeps running in the background.
6. Run the app: `python -m streamlit run streamlit_app.py`. The browser opens at http://localhost:8501.
7. Try it: Chat > Change data > Sample > Load sample data, then ask "Calculate total sales by region and draw a bar chart".
8. Optional checks: `python -m pytest` (the Explore charts test needs altair, installed by step 4).
9. Optional MySQL for testing: `docker compose up -d`, then Connections > MySQL, host localhost, port 3006.

Problems: "streamlit not found" means the environment is not active (repeat step 3). "AI model offline" in the sidebar means Ollama is not running or the model is not pulled (step 5).
