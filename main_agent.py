import os
import json
import subprocess
import hashlib
import smtplib
from datetime import datetime
from email.mime.text import MIMEText
import shutil

# -------------------------
# CONFIG
# -------------------------
PRD_FILE = "prd_documents/PRD_Analyzer_current.txt"
STRUCTURE_PROMPT_FILE = "prompts/structure_prompt.txt"
CONTENT_PROMPT_FILE = "prompts/content_prompt.txt"
FEEDBACK_PROMPT_FILE = "prompts/feedback_prompt.txt"

STATE_FILE = "prd_state.json"
REPORT_FILE = "reports/PRD_Analyzer_report.txt"
VERSIONS_FOLDER = "versions"

MODEL_NAME = "llama3"

EMAIL_SENDER = "prd.workflow.agent@gmail.com"
EMAIL_PASSWORD = "lwsywnxpvefmpczt"
SMTP_SERVER = "smtp.gmail.com"
SMTP_PORT = 465


# -------------------------
# FILE HELPERS
# -------------------------
def load_file(file_path):
    with open(file_path, "r") as file:
        return file.read()


def get_file_hash(file_path):
    with open(file_path, "rb") as f:
        return hashlib.md5(f.read()).hexdigest()


def get_last_hash(state_data):
    return state_data.get("last_hash", "")


def get_next_version():
    if not os.path.exists(VERSIONS_FOLDER):
        os.makedirs(VERSIONS_FOLDER)

    existing = os.listdir(VERSIONS_FOLDER)
    versions = [int(f.replace("v", "").replace(".txt", "")) for f in existing if f.startswith("v")]

    if not versions:
        return "v1"
    else:
        return f"v{max(versions) + 1}"


# -------------------------
# OLLAMA CALL
# -------------------------
def run_ollama(prompt_text, document_text):
    full_prompt = prompt_text + "\n\nPRD Document:\n" + document_text

    result = subprocess.run(
        ["ollama", "run", MODEL_NAME],
        input=full_prompt,
        text=True,
        capture_output=True
    )

    return result.stdout


# -------------------------
# SCORE EXTRACTION
# -------------------------
def extract_score(text, keyword):
    import re
    matches = re.findall(rf"{keyword}.*?(\d+)", text, re.IGNORECASE | re.DOTALL)
    if matches:
        return int(matches[0])
    return 0


# -------------------------
# DECISION ENGINE
# -------------------------
def make_decision(overall_score, structure_output):
    if "Missing Critical Sections" in structure_output and "None" not in structure_output:
        return "Reject"
    elif overall_score < 60:
        return "Revise"
    elif 60 <= overall_score <= 75:
        return "Review"
    else:
        return "Approve"


# -------------------------
# EMAIL FUNCTION
# -------------------------
def send_email(receiver, subject, body):
    msg = MIMEText(body)
    msg["Subject"] = subject
    msg["From"] = EMAIL_SENDER
    msg["To"] = receiver

    with smtplib.SMTP_SSL(SMTP_SERVER, SMTP_PORT) as server:
        server.login(EMAIL_SENDER, EMAIL_PASSWORD)
        server.sendmail(EMAIL_SENDER, receiver, msg.as_string())


# -------------------------
# UPDATE STATE JSON
# -------------------------
def update_state(state_data):
    with open(STATE_FILE, "w") as file:
        json.dump(state_data, file, indent=4)


# -------------------------
# MAIN AGENT
# -------------------------
def main():
    print("Starting PRD Analyzer Agent...")

    # Load state
    with open(STATE_FILE, "r") as file:
        state_data = json.load(file)

    # Hash check
    current_hash = get_file_hash(PRD_FILE)
    last_hash = get_last_hash(state_data)

    if last_hash == current_hash:
        print("No changes detected in PRD. Agent exiting.")
        return
    else:
        print("Document changed. New version will be created.")
        print("Document Hash:", current_hash)

    # Create version
    version_label = get_next_version()
    versioned_file = os.path.join(VERSIONS_FOLDER, version_label + ".txt")
    shutil.copy(PRD_FILE, versioned_file)
    print("Created new version:", version_label)

    # Load prompts and PRD
    prd_text = load_file(PRD_FILE)
    structure_prompt = load_file(STRUCTURE_PROMPT_FILE)
    content_prompt = load_file(CONTENT_PROMPT_FILE)
    feedback_prompt = load_file(FEEDBACK_PROMPT_FILE)

    # Run structure analysis
    print("Running Structure Analysis...")
    structure_output = run_ollama(structure_prompt, prd_text)
    print(structure_output)

    # Run content analysis
    print("Running Content Review...")
    content_output = run_ollama(content_prompt, prd_text)
    print(content_output)

    # Extract scores
    structure_score = extract_score(structure_output, "Structure Score")
    content_score = extract_score(content_output, "Content Score")

    overall_score = int((structure_score * 0.4) + (content_score * 0.6))

    # Decision
    decision = make_decision(overall_score, structure_output)

    print("Structure Score:", structure_score)
    print("Content Score:", content_score)
    print("Overall Score:", overall_score)
    print("Decision:", decision)

    # Generate report
    feedback_input = f"""
Structure Issues:
{structure_output}

Content Issues:
{content_output}

Structure Score: {structure_score}
Content Score: {content_score}
Overall Score: {overall_score}
Decision: {decision}
"""

    feedback_output = run_ollama(feedback_prompt, feedback_input)

    with open(REPORT_FILE, "w") as report_file:
        report_file.write(feedback_output)

    print("Report generated.")

    # Update state
    state_data.update({
        "version": version_label,
        "status": decision,
        "structure_score": structure_score,
        "content_score": content_score,
        "overall_score": overall_score,
        "decision": decision,
        "last_updated": str(datetime.now()),
        "last_hash": current_hash
    })

    update_state(state_data)

    # Email body
    email_body = f"""
PRD Workflow Update

Document: {state_data['document_name']}
Version: {version_label}
Decision: {decision}

Structure Score: {structure_score}
Content Score: {content_score}
Overall Score: {overall_score}

Report generated and stored.
"""

    # Recipients logic
    recipients = []

    if decision == "Revise":
        recipients = [state_data["author_email"]]

    elif decision == "Review":
        recipients = [
            state_data["author_email"],
            state_data["reviewer_email"]
        ]

    elif decision == "Approve":
        recipients = [
            state_data["author_email"],
            state_data["reviewer_email"],
            state_data["approver_email"]
        ]

    recipients = list(set(recipients))

    for email in recipients:
        send_email(email, "PRD Workflow Update", email_body)

    print("Emails sent to:", recipients)
    print("PRD Analysis Complete.")


if __name__ == "__main__":
    main()