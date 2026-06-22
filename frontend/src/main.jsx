import React, { useEffect, useMemo, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import { askReview, clearReviews, downloadUrl, getReview, getReviews, reviewPastedCode, reviewUploadedFile } from "./api";
import "./styles.css";

const LANGS = [
  ["auto", "Auto detect"],
  ["javascript", "JavaScript"],
  ["python", "Python"],
  ["java", "Java"],
  ["react", "React / JSX"],
  ["typescript", "TypeScript"],
  ["html", "HTML"],
  ["css", "CSS"],
  ["json", "JSON"],
  ["text", "Plain text"],
];

const samples = {
  javascript: {
    project: "JavaScript Security Review",
    name: "bad-javascript-app.js",
    lang: "auto",
    code: `function loginUser(username, password) {
  console.log("User login data:", username, password);

  if (username == "admin" && password == "1234") {
    localStorage.setItem("role", "admin");
    return true;
  }

  return false;
}

function showProfile(user) {
  document.getElementById("profile").innerHTML = user.bio;

  if (user.isAdmin = true) {
    document.getElementById("adminPanel").style.display = "block";
  }
}

fetch("/api/users")
  .then(res => res.json())
  .then(data => {
    data.forEach(user => showProfile(user));
  });

function calculateTotal(items) {
  let total = 0;
  for (i = 0; i < items.length; i++) {
    total = total + items[i].price;
  }
  return total;
}

const secretKey = "sk_live_123456789";`,
  },
  python: {
    project: "Python Security Review",
    name: "bad-python-service.py",
    lang: "auto",
    code: `import sqlite3

API_KEY = "sk_test_123456"
ADMIN_PASSWORD = "admin123"

def login(username, password):
    print("Login:", username, password)

    if username == "admin" and password == ADMIN_PASSWORD:
        return True

    return False


def get_user(user_id):
    conn = sqlite3.connect("users.db")
    cursor = conn.cursor()

    query = "SELECT * FROM users WHERE id = " + user_id
    cursor.execute(query)

    user = cursor.fetchone()
    conn.close()

    return user


def calculate_discount(price, user):
    if user["role"] == "admin":
        return price * 0.5

    if price > 100:
        return price * 0.9

    return price


def save_file(filename, content):
    file = open("uploads/" + filename, "w")
    file.write(content)
    file.close()

    return "uploads/" + filename


user_id = input("Enter user id: ")
print(get_user(user_id))`,
  },
  java: {
    project: "Java Service Review",
    name: "UserService.java",
    lang: "auto",
    code: `import java.sql.*;

public class UserService {
    private String dbPassword = "admin123";

    public String getUser(String id, Connection conn) throws Exception {
        Statement stmt = conn.createStatement();
        String sql = "SELECT name FROM users WHERE id = " + id;
        ResultSet rs = stmt.executeQuery(sql);
        System.out.println("SQL: " + sql);
        if (rs.next()) {
            return rs.getString("name");
        }
        return null;
    }
}`,
  },
  css: {
    project: "CSS Accessibility Review",
    name: "bad-layout.css",
    lang: "auto",
    code: `body {
  background: white;
  color: #f5f5f5;
  font-size: 12px;
  margin: 0px;
}

.container {
  width: 1200px;
  height: 900px;
  overflow: hidden;
  padding: 5px !important;
  background: #ffffff;
}

.button {
  background: red !important;
  color: green;
  padding: 3px;
  border: none;
  cursor: pointer;
}

.button {
  background: blue;
  font-size: 10px;
}

.card {
  position: absolute;
  top: 500px;
  left: 900px;
  width: 700px;
  z-index: 999999;
}

.title {
  color: #eeeeee;
  background-color: #ffffff;
  text-align: center;
  font-weight: bold;
}

input {
  outline: none;
  border: 0;
}

@media screen and (max-width: 600px) {
  .container {
    width: 1200px;
  }

  .card {
    left: 800px;
  }
}`,
  },
};

function Pill({ children, tone = "neutral" }) {
  return <span className={`pill ${tone.toLowerCase()}`}>{children}</span>;
}

function scoreTone(score) {
  if (score >= 90) return "good";
  if (score >= 70) return "ok";
  if (score >= 45) return "warn";
  return "bad";
}

function ScorePanel({ current }) {
  const review = current?.review;
  const score = current?.health_score ?? 0;
  const metrics = review?.metrics || { high: 0, medium: 0, low: 0, issue_count: 0 };
  return (
    <section className="card score-card">
      <h3>Current result</h3>
      <div className={`score-box ${scoreTone(score)}`}>
        <strong>{score}</strong>
        <span>{review?.status || "Ready"}</span>
      </div>
      {review && (
        <div className="detection-box">
          <b>Reviewed as {review.language}</b>
          <p>Source: {review.language_source}</p>
          {review.language_mismatch && <p className="warning-text">{review.language_note}</p>}
          <small>Fixed download: {current.recommended_file_name}</small>
        </div>
      )}
      <div className="mini-stats">
        <span><b>{metrics.high}</b> High</span>
        <span><b>{metrics.medium}</b> Medium</span>
        <span><b>{metrics.low}</b> Low</span>
      </div>
      <div className="focus-list">
        {(review?.issues || []).slice(0, 5).map((item, idx) => (
          <div key={idx}><Pill tone={item.severity}>{item.severity}</Pill> {item.title}</div>
        ))}
        {review && !review.issues.length && <p className="muted">No blocking issues were found.</p>}
        {!review && <p className="muted">Run a review to see the score.</p>}
      </div>
    </section>
  );
}

function App() {
  const [projectName, setProjectName] = useState("Code Review");
  const [fileName, setFileName] = useState("reviewed-code");
  const [language, setLanguage] = useState("auto");
  const [code, setCode] = useState("");
  const [file, setFile] = useState(null);
  const [current, setCurrent] = useState(null);
  const [reviews, setReviews] = useState([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [tab, setTab] = useState("summary");
  const [question, setQuestion] = useState("");
  const [answer, setAnswer] = useState("");
  const resultsRef = useRef(null);

  async function loadReviews() {
    try {
      setReviews(await getReviews());
    } catch {
      // backend may still be starting
    }
  }

  useEffect(() => { loadReviews(); }, []);

  async function runPaste() {
    setError("");
    setLoading(true);
    try {
      const result = await reviewPastedCode({ project_name: projectName, file_name: fileName, code, language_preference: language });
      setCurrent(result);
      setTab("summary");
      setAnswer("");
      await loadReviews();
      setTimeout(() => resultsRef.current?.scrollIntoView({ behavior: "smooth" }), 80);
    } catch (err) {
      setError(err.message || "Review failed");
    } finally {
      setLoading(false);
    }
  }

  async function runUpload() {
    if (!file) {
      setError("Choose a source file first.");
      return;
    }
    setError("");
    setLoading(true);
    try {
      const result = await reviewUploadedFile({ projectName, languagePreference: language, file });
      setCurrent(result);
      setFileName(file.name);
      setTab("summary");
      setAnswer("");
      await loadReviews();
      setTimeout(() => resultsRef.current?.scrollIntoView({ behavior: "smooth" }), 80);
    } catch (err) {
      setError(err.message || "Upload review failed");
    } finally {
      setLoading(false);
    }
  }

  function loadSample(kind) {
    const sample = samples[kind];
    setProjectName(sample.project);
    setFileName(sample.name);
    setLanguage(sample.lang);
    setCode(sample.code);
    setCurrent(null);
    setTab("summary");
  }

  async function openReview(id) {
    const full = await getReview(id);
    setCurrent(full);
    setTab("summary");
    setTimeout(() => resultsRef.current?.scrollIntoView({ behavior: "smooth" }), 50);
  }

  async function ask() {
    if (!current || !question.trim()) return;
    const res = await askReview(current.id, question);
    setAnswer(res.answer);
  }

  const issues = useMemo(() => current?.review?.issues || [], [current]);

  return (
    <div className="app">
      <aside className="sidebar">
        <div className="brand">
          <span className="smile">🙂</span>
          <div><h2>ReviewCodeAI</h2><p>Review by actual code, not file name.</p></div>
        </div>
        <nav>
          <button onClick={() => window.scrollTo({ top: 0, behavior: "smooth" })}>New review</button>
          <button onClick={() => resultsRef.current?.scrollIntoView({ behavior: "smooth" })}>Results</button>
          <button onClick={async () => { await clearReviews(); setReviews([]); setCurrent(null); }}>Clear history</button>
        </nav>
        <section className="history">
          <h3>Recent reviews</h3>
          {reviews.map((review) => (
            <button className="history-item" key={review.id} onClick={() => openReview(review.id)}>
              <b>{review.project_name}</b>
              <span>Original: {review.file_name}</span>
              <span>Download: {review.recommended_file_name}</span>
              <small>{review.health_score}/100 · {review.language}</small>
            </button>
          ))}
          {!reviews.length && <p className="muted">No reviews yet.</p>}
        </section>
      </aside>

      <main>
        <section className="hero card">
          <div>
            <h1>ReviewCodeAI</h1>
            <p>Paste or upload code. The app detects the technology, warns if the file name is wrong, creates a language-specific review, and downloads the fixed draft with the correct extension.</p>
          </div>
          <div className="hero-actions">
            <button onClick={() => loadSample("javascript")}>Wrong JS</button>
            <button onClick={() => loadSample("python")}>Wrong Python</button>
            <button onClick={() => loadSample("java")}>Wrong Java</button>
            <button onClick={() => loadSample("css")}>Wrong CSS</button>
          </div>
        </section>

        <div className="grid">
          <section className="card review-card">
            <div className="section-head">
              <span>New review</span>
              <button disabled={loading} onClick={runPaste}>{loading ? "Reviewing..." : "Review pasted code"}</button>
            </div>
            <h2>Paste or upload source code</h2>
            <div className="form-grid">
              <label>Project name<input value={projectName} onChange={(e) => setProjectName(e.target.value)} /></label>
              <label>Optional original file name<input value={fileName} onChange={(e) => setFileName(e.target.value)} placeholder="Example: service.py or leave as reviewed-code" /></label>
              <label>Review as<select value={language} onChange={(e) => setLanguage(e.target.value)}>{LANGS.map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select></label>
            </div>
            <textarea value={code} onChange={(e) => setCode(e.target.value)} placeholder="Paste JavaScript, Python, Java, HTML, CSS, JSON..." spellCheck="false" />
            <div className="sample-row">
              <button onClick={() => loadSample("javascript")}>Load JS sample</button>
              <button onClick={() => loadSample("python")}>Load Python sample</button>
              <button onClick={() => loadSample("java")}>Load Java sample</button>
              <button onClick={() => loadSample("css")}>Load CSS sample</button>
              <button onClick={() => setCode("")}>Clear code</button>
            </div>
            <div className="upload-box">
              <div><h3>Upload source file</h3><p>File extension helps, but actual code content wins when they disagree.</p></div>
              <input type="file" onChange={(e) => setFile(e.target.files?.[0] || null)} />
              <button onClick={runUpload} disabled={loading}>Review uploaded file</button>
            </div>
            {error && <div className="error">{error}</div>}
          </section>
          <ScorePanel current={current} />
        </div>

        <section className="card results" ref={resultsRef}>
          <div className="tabs">
            <button className={tab === "summary" ? "active" : ""} onClick={() => setTab("summary")}>Summary</button>
            <button className={tab === "issues" ? "active" : ""} onClick={() => setTab("issues")}>Issues</button>
            <button className={tab === "fixed" ? "active" : ""} onClick={() => setTab("fixed")}>Fixed code</button>
            <button className={tab === "tests" ? "active" : ""} onClick={() => setTab("tests")}>Tests</button>
            <button className={tab === "ask" ? "active" : ""} onClick={() => setTab("ask")}>Agent Q&A</button>
          </div>
          {!current && <div className="empty"><h2>No review yet</h2><p>Paste code or load a sample. The result will show the detected technology and correct download file name.</p></div>}

          {current && tab === "summary" && (
            <div>
              <h2>{current.project_name}</h2>
              <p className="muted">Original: {current.file_name} · Reviewed as {current.language} · Score {current.health_score}/100</p>
              <p><b>Fixed download name:</b> {current.recommended_file_name}</p>
              {current.review.language_mismatch && <div className="warning">{current.review.language_note}</div>}
              <p>{current.review.summary}</p>
              <h3>Strengths</h3>
              <ul>{current.review.strengths.map((item, idx) => <li key={idx}>{item}</li>)}</ul>
              <h3>Next steps</h3>
              <ul>{current.review.next_steps.map((item, idx) => <li key={idx}>{item}</li>)}</ul>
              <div className="downloads">
                <a href={downloadUrl(current.id, "report")}>Download report</a>
                <a href={downloadUrl(current.id, "fixed")}>Download fixed code</a>
                <a href={downloadUrl(current.id, "tests")}>Download tests</a>
              </div>
            </div>
          )}

          {current && tab === "issues" && (
            <div>
              <h2>Issues found</h2>
              {!issues.length && <p>No blocking issues found.</p>}
              {issues.map((item, idx) => (
                <div className="issue" key={idx}>
                  <div className="issue-title"><b>#{idx + 1} {item.title}</b><Pill tone={item.severity}>{item.severity}</Pill></div>
                  <p><b>Line {item.line}</b> · {item.category}</p>
                  <pre>{item.evidence}</pre>
                  <p>{item.suggestion}</p>
                  <small>Example: {item.example}</small>
                </div>
              ))}
            </div>
          )}

          {current && tab === "fixed" && (
            <div>
              <div className="code-head"><h2>Fixed code draft</h2><a href={downloadUrl(current.id, "fixed")}>Download fixed code</a></div>
              <pre className="code-block">{current.fixed_code}</pre>
            </div>
          )}

          {current && tab === "tests" && (
            <div>
              <div className="code-head"><h2>Generated tests / checklist</h2><a href={downloadUrl(current.id, "tests")}>Download tests</a></div>
              <pre className="code-block">{current.test_code}</pre>
            </div>
          )}

          {current && tab === "ask" && (
            <div>
              <h2>Ask about this review</h2>
              <div className="ask-row"><input value={question} onChange={(e) => setQuestion(e.target.value)} placeholder="Why this score? What file name will download?" /><button onClick={ask}>Ask</button></div>
              {answer && <div className="answer">{answer}</div>}
            </div>
          )}
        </section>
      </main>
    </div>
  );
}

createRoot(document.getElementById("root")).render(<App />);
