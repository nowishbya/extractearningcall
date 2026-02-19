"""
PDF generator for cleaned earnings call transcripts.
Uses fpdf2 to create formatted PDFs with headers and speaker labels.
"""

import re
from fpdf import FPDF
from typing import List, Tuple, Dict, Optional


def sanitize_text(text: str) -> str:
    """Convert smart quotes and other Unicode punctuation to ASCII equivalents."""
    replacements = {
        '\u2018': "'",   # left single quote
        '\u2019': "'",   # right single quote
        '\u201C': '"',   # left double quote
        '\u201D': '"',   # right double quote
        '\u2013': '-',   # en dash
        '\u2014': '--',  # em dash
        '\u2026': '...', # ellipsis
        '\u00A0': ' ',   # non-breaking space
        '\u200B': '',    # zero-width space
        '\u2002': ' ',   # en space
        '\u2003': ' ',   # em space
    }
    for char, replacement in replacements.items():
        text = text.replace(char, replacement)
    return text.encode('latin-1', errors='replace').decode('latin-1')


class EarningsCallPDF(FPDF):
    """Custom PDF with header and footer for earnings call transcripts."""

    def __init__(self, company_name: str = "Earnings Call Transcript", call_date: str = ""):
        super().__init__()
        self.company_name = company_name
        self.call_date = call_date

    def header(self):
        self.set_fill_color(59, 130, 246)
        self.rect(0, 0, 210, 3, 'F')

        self.set_font('Helvetica', 'B', 14)
        self.set_text_color(30, 30, 30)
        self.set_y(8)
        self.cell(0, 8, self.company_name, new_x="LMARGIN", new_y="NEXT", align='L')

        if self.call_date:
            self.set_font('Helvetica', '', 9)
            self.set_text_color(120, 120, 120)
            self.cell(0, 5, self.call_date, new_x="LMARGIN", new_y="NEXT", align='L')

        self.set_draw_color(200, 200, 200)
        self.line(10, self.get_y() + 2, 200, self.get_y() + 2)
        self.ln(6)

    def footer(self):
        self.set_y(-15)
        self.set_font('Helvetica', 'I', 8)
        self.set_text_color(150, 150, 150)
        self.cell(0, 10, f'Page {self.page_no()}/{{nb}}', align='C')


# Speaker patterns for parsing cleaned text
SPEAKER_PATTERN = re.compile(
    r'^([A-Z][a-zA-Z\.\-\' ]+(?:,\s*[A-Za-z\.\-\/\' &]+)*)\s*:\s*(.*)',
)

SPEAKER_PATTERN_DASH = re.compile(
    r'^([A-Z][a-zA-Z\.\-\' ]+\s*(?:--|-|\u2013|\u2014)\s*[A-Za-z\.\-\/\' &,]+(?:\s*(?:--|-|\u2013|\u2014)\s*[A-Za-z\.\-\/\' &,]+)*)\s*:\s*(.*)',
)

SIMPLE_SPEAKER = re.compile(
    r'^((?:Conference\s+)?Operator|Moderator)\s*:\s*(.*)',
    re.IGNORECASE,
)


def parse_speaker_parts(full_label: str) -> Tuple[str, str]:
    """Split 'Andy Jassy, CEO, Amazon' into ('Andy Jassy', 'CEO, Amazon')."""
    parts = full_label.split(',', 1)
    name = parts[0].strip()
    role = parts[1].strip() if len(parts) > 1 else ""
    return name, role


# Words that appear in sentences but never in speaker names
_NON_SPEAKER_WORDS = {
    'they', 'them', 'their', 'these', 'those', 'this', 'that',
    'we', 'our', 'us', 'you', 'your',
    'the', 'a', 'an', 'is', 'are', 'was', 'were', 'be', 'been',
    'has', 'have', 'had', 'do', 'does', 'did',
    'can', 'could', 'will', 'would', 'shall', 'should', 'may', 'might', 'must',
    'not', 'no', 'but', 'or', 'and', 'if', 'for', 'with', 'from', 'to', 'in',
    'on', 'at', 'by', 'about', 'into', 'over', 'after', 'before',
    'also', 'just', 'so', 'very', 'really', 'now', 'here', 'there',
    'it', 'its', 'what', 'which', 'who', 'how', 'when', 'where', 'why',
    'all', 'each', 'every', 'both', 'few', 'more', 'most', 'other', 'some',
    'going', 'think', 'know', 'want', 'need', 'make', 'take', 'see', 'get',
    'run', 'look', 'come', 'go', 'say', 'said',
}


def _is_plausible_speaker(label: str) -> bool:
    """Check if a matched label is plausibly a speaker name, not a sentence fragment."""
    label = label.strip()
    
    # Too long to be a name
    if len(label) > 60:
        return False
    
    words = label.split()
    
    # Too many words for a name (even with title: "Andy Jassy, CEO, Amazon" = 4)
    if len(words) > 6:
        return False
    
    # Check if any word is a common English word (case-insensitive)
    for word in words:
        # Strip commas/periods for comparison
        clean = word.strip('.,;:').lower()
        if clean in _NON_SPEAKER_WORDS:
            return False
    
    return True


def parse_into_blocks(cleaned_text: str) -> List[Tuple[str, str]]:
    """Parse cleaned text into (speaker_label, dialogue_text) blocks."""
    blocks = []
    current_speaker = ""
    current_dialogue_lines = []

    for line in cleaned_text.split('\n'):
        stripped = line.strip()

        speaker_match = None
        for pattern in [SPEAKER_PATTERN_DASH, SPEAKER_PATTERN, SIMPLE_SPEAKER]:
            speaker_match = pattern.match(stripped)
            if speaker_match:
                # Validate that the matched label is actually a speaker name
                candidate = speaker_match.group(1).strip()
                if _is_plausible_speaker(candidate):
                    break
                else:
                    speaker_match = None  # Reject — it's a sentence, not a name

        if speaker_match:
            if current_speaker:
                blocks.append((current_speaker, '\n'.join(current_dialogue_lines).strip()))
            current_speaker = speaker_match.group(1).strip()
            rest = speaker_match.group(2).strip()
            current_dialogue_lines = [rest] if rest else []
        else:
            current_dialogue_lines.append(line)

    if current_speaker:
        blocks.append((current_speaker, '\n'.join(current_dialogue_lines).strip()))

    return blocks


def generate_preview_html(cleaned_text: str) -> str:
    """Generate an HTML preview of the formatted transcript."""
    blocks = parse_into_blocks(cleaned_text)
    html_parts = []

    for i, (speaker, dialogue) in enumerate(blocks):
        name, role = parse_speaker_parts(speaker)

        if i > 0:
            html_parts.append('<hr class="speaker-divider">')

        html_parts.append('<div class="preview-block">')
        html_parts.append(f'  <div class="preview-speaker">{_esc(name)}</div>')
        if role:
            html_parts.append(f'  <div class="preview-role">{_esc(role)}</div>')

        if dialogue:
            paragraphs = dialogue.split('\n\n')
            for para in paragraphs:
                clean_para = para.strip().replace('\n', ' ')
                if clean_para:
                    html_parts.append(f'  <p class="preview-dialogue">{_esc(clean_para)}</p>')

        html_parts.append('</div>')

    return '\n'.join(html_parts)


def _esc(text: str) -> str:
    """Escape HTML special characters."""
    return text.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')


def generate_pdf(
    cleaned_text: str,
    company_name: str = "Earnings Call Transcript",
    call_date: str = "",
    vocab_list: Optional[List[Dict[str, str]]] = None,
) -> bytes:
    """Generate a formatted PDF from cleaned earnings call text."""
    pdf = EarningsCallPDF(company_name=company_name, call_date=call_date)
    pdf.alias_nb_pages()
    pdf.add_page()
    pdf.set_auto_page_break(auto=True, margin=20)

    blocks = parse_into_blocks(cleaned_text)

    for i, (speaker, dialogue) in enumerate(blocks):
        # Divider line between speakers
        if i > 0:
            pdf.ln(3)
            y = pdf.get_y()
            pdf.set_draw_color(200, 200, 200)
            pdf.line(10, y, 200, y)
            pdf.ln(5)

        name, role = parse_speaker_parts(speaker)

        # Speaker name — bold blue
        pdf.set_font('Helvetica', 'B', 11)
        pdf.set_text_color(37, 99, 235)
        pdf.cell(0, 7, sanitize_text(name), new_x="LMARGIN", new_y="NEXT")

        # Role — smaller gray
        if role:
            pdf.set_font('Helvetica', '', 8)
            pdf.set_text_color(130, 130, 130)
            pdf.cell(0, 5, sanitize_text(role), new_x="LMARGIN", new_y="NEXT")

        pdf.ln(2)

        # Dialogue text
        pdf.set_font('Helvetica', '', 10)
        pdf.set_text_color(40, 40, 40)

        if dialogue:
            pdf.multi_cell(0, 6, sanitize_text(dialogue), new_x="LMARGIN", new_y="NEXT")

        pdf.ln(2)

    # Append Vocabulary Glossary if present
    if vocab_list:
        pdf.add_page()
        # Title
        pdf.set_font('Helvetica', 'B', 16)
        pdf.set_text_color(30, 30, 30)
        pdf.cell(0, 10, "Vocabulary Glossary", new_x="LMARGIN", new_y="NEXT")
        pdf.ln(5)

        for item in vocab_list:
            term = item.get('term', '')
            en = item.get('en', '')
            
            # Term - Bold Blue
            pdf.set_font('Helvetica', 'B', 12)
            pdf.set_text_color(37, 99, 235)
            pdf.multi_cell(0, 6, sanitize_text(term), new_x="LMARGIN", new_y="NEXT")

            # Definition - Normal Gray
            pdf.set_font('Helvetica', '', 10)
            pdf.set_text_color(60, 60, 60)
            pdf.multi_cell(0, 6, sanitize_text(en), new_x="LMARGIN", new_y="NEXT")
            
            pdf.ln(4)

    return pdf.output()
