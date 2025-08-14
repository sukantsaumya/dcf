from flask import Flask, render_template, request
from werkzeug.utils import secure_filename
import os
import analysis_engine # Imports our other python script

app = Flask(__name__)
app.config['UPLOAD_FOLDER'] = 'uploads/'

# Create the uploads folder if it doesn't exist
os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)

@app.route('/')
def index():
    return render_template('index.html')

@app.route('/analyze', methods=['POST'])
def analyze():
    if 'pdf_file' not in request.files:
        return "No file part"
    
    file = request.files['pdf_file']
    if file.filename == '':
        return "No selected file"

    if file and file.filename.endswith('.pdf'):
        filename = secure_filename(file.filename)
        pdf_path = os.path.join(app.config['UPLOAD_FOLDER'], filename)
        file.save(pdf_path)
        
        # Run our analysis engine on the uploaded file
        forecast_results = analysis_engine.run_analysis(pdf_path)
        
        if forecast_results:
            return render_template('results.html', data=forecast_results)
        else:
            return "Could not extract data from the PDF. The format might be unsupported."
    
    return "Invalid file type. Please upload a PDF."

if __name__ == '__main__':
    app.run(debug=True)