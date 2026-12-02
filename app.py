from flask import Flask, render_template
import sqlite3

app = Flask(__name__)

@app.route('/')
def index():
    conn = sqlite3.connect('hr_analogs.db')
    conn.row_factory = sqlite3.Row
    c = conn.cursor()
    c.execute("SELECT title, author, abstract, url, source FROM articles")
    rows = c.fetchall()
    conn.close()
    return render_template('index.html', articles=rows)

if __name__ == '__main__':
    app.run(debug=True)