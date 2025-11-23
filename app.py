import streamlit as st
import google.generativeai as genai
from PIL import Image
import pandas as pd
import io
import json
import re

# -----------------------------------------------------------------------------
# KONFIGURASJON OG OPPSETT
# -----------------------------------------------------------------------------
st.set_page_config(
    page_title="Kursfortegnelse Scanner",
    page_icon="⚡",
    layout="wide"
)

# Initialiser session state for å holde på data mellom oppdateringer
if "circuits_df" not in st.session_state:
    st.session_state.circuits_df = pd.DataFrame(columns=[
        "kursNr", "betegnelse", "vern", "installasjonsMetode", 
        "kabelLengde", "kabel", "rekkeklemme"
    ])
if "processed" not in st.session_state:
    st.session_state.processed = False

# -----------------------------------------------------------------------------
# HJELPEFUNKSJONER
# -----------------------------------------------------------------------------

def configure_gemini(api_key):
    """Konfigurerer Gemini API."""
    try:
        genai.configure(api_key=api_key)
        return True
    except Exception as e:
        st.error(f"Feil ved konfigurering av API-nøkkel: {e}")
        return False

def extract_data_from_images(images, api_key):
    """
    Sender bilder til Gemini Flash for å trekke ut tabelldata.
    Bruker systeminstruksene definert i prompten.
    """
    model = genai.GenerativeModel('gemini-2.5-flash')
    
    # Systeminstruks / Prompt
    system_prompt = """
    Du er en ekspert på norske elektriske anlegg og kursfortegnelser. 
    Oppgaven din er å analysere bildene av kursfortegnelsen og trekke ut strukturerte data.
    
    Vennligst returner dataene KUN som en liste av JSON-objekter. Ingen markdown-formattering (```json), bare ren tekst som starter med [ og slutter med ].
    
    Feltene som skal trekkes ut for hver rad er:
    - kursNr (f.eks. "1", "2", "Komfyrvakt", "1.1")
    - betegnelse (Hva kursen går til, f.eks. "Lys stue", "Varmekabel bad")
    - vern (Sikringsstørrelse/karakteristikk, f.eks. "16A B", "15/2.5")
    - installasjonsMetode (f.eks. "A1", "C", "Skjult")
    - kabelLengde (Lengde i meter)
    - kabel (Kabeltype og tverrsnitt, f.eks. "PN 3x2.5", "PR 2x1.5")
    - rekkeklemme (Evt. rekkeklemmenummer)

    Hvis et felt er tomt eller uleselig, la det være en tom streng "".
    Vær nøye med å lese håndskrift hvis det finnes.
    Sorter resultatet basert på 'kursNr' i naturlig rekkefølge (1, 2, 3... 10).
    """
    
    content = [system_prompt]
    for img in images:
        content.append(img)
        
    try:
        response = model.generate_content(content)
        text_response = response.text
        
        # Rens responsen for å sikre valid JSON
        # Fjerner markdown code blocks hvis modellen legger dem til
        clean_json = text_response.strip()
        if clean_json.startswith("```json"):
            clean_json = clean_json[7:]
        if clean_json.startswith("```"):
            clean_json = clean_json[3:]
        if clean_json.endswith("```"):
            clean_json = clean_json[:-3]
            
        data = json.loads(clean_json)
        return data
    except Exception as e:
        st.error(f"En feil oppstod under AI-analysen: {e}")
        return []

def convert_df_to_excel(df):
    """Konverterer DataFrame til Excel bytes for nedlasting."""
    output = io.BytesIO()
    with pd.ExcelWriter(output, engine='xlsxwriter') as writer:
        df.to_excel(writer, index=False, sheet_name='Kursfortegnelse')
        # Auto-juster kolonnebredde (enkel tilnærming)
        worksheet = writer.sheets['Kursfortegnelse']
        for idx, col in enumerate(df.columns):
            max_len = max(df[col].astype(str).map(len).max(), len(col)) + 2
            worksheet.set_column(idx, idx, max_len)
    return output.getvalue()

def generate_mailto_link(df):
    """Genererer en mailto-lenke med data som tekst i kroppen."""
    subject = "Kursfortegnelse"
    body = df.to_csv(index=False, sep="\t") # Tab-separert for bedre lesbarhet i e-post
    # Enkel URL-encoding
    import urllib.parse
    body_encoded = urllib.parse.quote(body)
    return f"mailto:?subject={subject}&body={body_encoded}"

# -----------------------------------------------------------------------------
# HOVEDAPPLIKASJON (UI)
# -----------------------------------------------------------------------------

def main():
    # --- Header ---
    col1, col2 = st.columns([1, 6])
    with col1:
        st.image("https://cdn-icons-png.flaticon.com/512/3662/3662817.png", width=60) # Illustrasjonsbilde
    with col2:
        st.title("Kursfortegnelse Scanner")
        st.markdown("Last opp bilder av sikringsskapet, så trekker AI ut dataene til Excel.")

    st.divider()

    # --- Sidebar: API Key ---
    with st.sidebar:
        st.header("Innstillinger")
        api_key = st.text_input("Google Gemini API Key", type="password", help="Få nøkkel fra aistudio.google.com")
        if not api_key:
            st.warning("Du må legge inn en API-nøkkel for å bruke skanneren.")
            st.stop()

    # --- Steg 1: Last opp bilder ---
    st.subheader("1. Last opp bilder")
    uploaded_files = st.file_uploader("Velg bilder (JPG, PNG)", type=['png', 'jpg', 'jpeg'], accept_multiple_files=True)

    process_button = st.button("⚡ Analyser og trekk ut data", type="primary", disabled=not uploaded_files)

    # --- Logikk: Prosessering ---
    if process_button and uploaded_files:
        if not configure_gemini(api_key):
            st.stop()
            
        with st.spinner("Analyserer bilder med AI... Dette kan ta noen sekunder."):
            pil_images = []
            for uploaded_file in uploaded_files:
                image = Image.open(uploaded_file)
                pil_images.append(image)
            
            extracted_data = extract_data_from_images(pil_images, api_key)
            
            if extracted_data:
                new_df = pd.DataFrame(extracted_data)
                # Sørg for at alle kolonner finnes selv om AI glemte noen
                expected_cols = ["kursNr", "betegnelse", "vern", "installasjonsMetode", "kabelLengde", "kabel", "rekkeklemme"]
                for col in expected_cols:
                    if col not in new_df.columns:
                        new_df[col] = ""
                
                # Oppdater session state
                st.session_state.circuits_df = new_df[expected_cols] # Sorter kolonner
                st.session_state.processed = True
                st.success("Analyse fullført! Se over dataene nedenfor.")
            else:
                st.error("Kunne ikke trekke ut data. Prøv med klarere bilder.")

    # --- Steg 2: Redigering ---
    if st.session_state.processed or not st.session_state.circuits_df.empty:
        st.divider()
        st.subheader("2. Se over og rediger")
        
        # Dataredigering (tilsvarer CircuitTable i React)
        edited_df = st.data_editor(
            st.session_state.circuits_df,
            num_rows="dynamic", # Tillat å legge til/fjerne rader
            use_container_width=True,
            column_config={
                "kursNr": st.column_config.TextColumn("Kurs Nr"),
                "betegnelse": st.column_config.TextColumn("Betegnelse / Kurs"),
                "vern": st.column_config.TextColumn("Vern"),
                "installasjonsMetode": st.column_config.TextColumn("Inst. Metode"),
                "kabelLengde": st.column_config.TextColumn("Lengde (m)"),
                "kabel": st.column_config.TextColumn("Kabel"),
                "rekkeklemme": st.column_config.TextColumn("Rekkeklemme"),
            },
            key="editor"
        )
        
        # Oppdater session state med redigert data (for eksport)
        st.session_state.circuits_df = edited_df

        # --- Handlinger: Eksport og Deling ---
        st.divider()
        col_export, col_email, col_dummy = st.columns([1, 1, 2])
        
        with col_export:
            excel_data = convert_df_to_excel(edited_df)
            st.download_button(
                label="📥 Last ned Excel",
                data=excel_data,
                file_name="kursfortegnelse.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
            
        with col_email:
            mailto_link = generate_mailto_link(edited_df)
            # Streamlit kan ikke åpne e-postklient direkte med en knapp uten hacks, 
            # så vi bruker en markdown lenke stylet som en knapp eller bare en lenke.
            st.markdown(f'''
                <a href="{mailto_link}" target="_blank" style="text-decoration:none;">
                    <button style="
                        background-color:#4F46E5;
                        color:white;
                        padding: 0.5rem 1rem;
                        border-radius: 0.375rem;
                        border: none;
                        font-weight: 600;
                        cursor: pointer;
                        width: 100%;">
                        📧 Send e-post
                    </button>
                </a>
                ''', unsafe_allow_html=True)

    # Knapp for å nullstille
    if st.session_state.processed:
        st.divider()
        if st.button("Start på nytt"):
            st.session_state.circuits_df = pd.DataFrame(columns=[
                "kursNr", "betegnelse", "vern", "installasjonsMetode", 
                "kabelLengde", "kabel", "rekkeklemme"
            ])
            st.session_state.processed = False
            st.rerun()

if __name__ == "__main__":
    main()