# NoteForge AI 📚

**Transform lecture materials into structured study notes, quick revision cards, and interactive MCQ quizzes.**

NoteForge AI is an offline-first Python desktop application designed to help students study more effectively. It extracts content from PDF and PowerPoint (PPTX) files and converts it into organised learning materials and practice quizzes.

## ✨ Features

- **PDF & PPTX Support:** Import lecture notes and presentations.
- **Automated Summarisation:** Generate structured study content from extracted text.
- **Two Summary Modes:** Detailed Study and Quick Revision.
- **Interactive Study Cards:** Navigate through generated topic cards.
- **MCQ Quiz Generation:** Generate multiple-choice questions from source material.
- **Quiz Navigation:** Move between questions and retain selected answers.
- **Score Tracking:** Review quiz performance and answers.
- **Offline Processing:** Core document processing and study features run locally.

## 🖥️ Application Screenshots

### 1. Home – Study Workspace
![NoteForge AI Home](assets/screenshots/home.png)

### 2. Detailed Study Cards
![Detailed Study Cards](assets/screenshots/StudyCards.png)

### 3. Quick Revision
![Quick Revision](assets/screenshots/quickrevision.png)

### 4. Interactive MCQ Quiz
![Quiz Mode](assets/screenshots/quiz.png)


## 🛠️ Technology Stack

| Technology | Purpose |
|---|---|
| Python | Core application development |
| Tkinter | Desktop graphical user interface |
| pdfplumber | PDF text extraction |
| python-pptx | PowerPoint content extraction |
| Scikit-learn | TF-IDF-based text analysis |
| NLTK | Natural Language Processing utilities |
| Regular Expressions | Text and definition pattern extraction |


## 📁 Project Structure

```text
NoteForge-AI/
│
├── app.py
├── requirements.txt
├── .gitignore
│
├── assets/
│   ├── favicon-64.png
│   ├── noteforge-icon-512.png
│   ├── noteforge-logo-light.png
│   └── noteforge.ico
│
├── noteforge/
│   ├── __init__.py
│   ├── core.py
│   ├── document_loader.py
│   ├── pdf_pages.py
│   ├── quiz.py
│   └── summarizer.py
│
└── samples/
    └── lecture_notes.pdf
```

## ⚙️ Installation & Setup

### 1. Clone the repository

```bash
git clone https://github.com/kevinpeak/Noteforge-AI-.git
```

### 2. Navigate to the project directory

```bash
cd Noteforge-AI-
```

### 3. Create a virtual environment

```bash
python -m venv .venv
```

### 4. Activate the virtual environment

**Windows PowerShell:**

```powershell
.\.venv\Scripts\Activate.ps1
```

### 5. Install dependencies

```bash
pip install -r requirements.txt
```

### 6. Run the application

```bash
python app.py
```

## 🔄 How It Works

1. Import a PDF or PPTX lecture document.
2. Extract text from the uploaded material.
3. Process the extracted content using text-processing and summarisation techniques.
4. Generate detailed study cards or quick revision cards.
5. Generate MCQ quizzes from identifiable concepts and definitions.
6. Attempt questions and review your performance.

## 🧠 Core Methodology

NoteForge AI uses offline text-processing techniques, including TF-IDF ranking, heading and content detection, and rule-based extraction.

The quiz generator identifies candidate concept-definition pairs and constructs MCQs using distractor selection rules.

The application does not depend on a cloud-based generative AI API.

## 🚀 Future Enhancements

- Improved semantic understanding and abstractive summarisation.
- More advanced question generation.
- Additional document formats.
- Study progress analytics.
- Enhanced revision and learning recommendations.

## 👨‍💻 Developer

**Kevin S George**

B.Tech CSE – Data Science & Machine Learning  
Lovely Professional University

## 📌 Repository

[GitHub – NoteForge AI](https://github.com/kevinpeak/Noteforge-AI-)

---

*NoteForge AI – Learn smarter. Revise faster. Practice better.*
