# transcript-advisor

## Run locally

```bash
pip install -r requirements.txt
streamlit run streamlit_app.py
```

## Deploy

- Push this repository to GitHub.
- Create a new Streamlit Community Cloud app from the repo.
- Add a secret named `app.password` or set `TRANSCRIPT_ADVISOR_PASSWORD` in the deployment dashboard if you want the app locked to a specific viewer.
- Keep `.streamlit/secrets.toml` out of version control and never store real student records in a public deployment.
