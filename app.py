from flask import Flask, render_template, request, send_file
import pandas as pd
import os

app = Flask(__name__)
UPLOAD_FOLDER = "uploads"
os.makedirs(UPLOAD_FOLDER, exist_ok=True)


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/process", methods=["POST"])
def process():
    file = request.files["file"]

    amounts = {
        "chicken": float(request.form.get("chicken", 0) or 0),
        "frozen": float(request.form.get("frozen", 0) or 0),
        "vegetables": float(request.form.get("vegetables", 0) or 0),
        "bakery": float(request.form.get("bakery", 0) or 0),
        "cleaning items": float(request.form.get("cleaning_items", 0) or 0),
        "oil": float(request.form.get("oil", 0) or 0)
    }

    cat7_name = request.form.get("cat7_name", "").strip().lower()
    cat7_amount = float(request.form.get("cat7_amount", 0) or 0)
    if cat7_name:
        amounts[cat7_name] = cat7_amount

    others_amount = float(request.form.get("others", 0) or 0)

    file_path = os.path.join(UPLOAD_FOLDER, file.filename)
    file.save(file_path)

    try:
        if file.filename.lower().endswith('.csv'):
            df = pd.read_csv(file_path)
        else:
            df = pd.read_excel(file_path, engine="openpyxl")
    except Exception as e:
        return f"Error reading file: {str(e)}"

    # Clean columns
    df.columns = [str(c).strip() for c in df.columns]

    col_name = "Inventory Asset Value"
    if col_name not in df.columns:
        if "Adjusted Value" in df.columns:
            col_name = "Adjusted Value"
        else:
            return f"Missing required column. Found: {', '.join(df.columns)}"

    df[col_name] = pd.to_numeric(df[col_name], errors="coerce").fillna(0)

    # Find category column
    cat_col = None
    for c in df.columns:
        if c.lower().replace("_", " ") == "category name":
            cat_col = c
            break

    if not cat_col:
        return "Missing 'Category Name' column"

    df["Adjustment Value"] = 0.0

    lower_cat = df[cat_col].astype(str).str.strip().str.lower()
    processed_indices = pd.Series(False, index=df.index)

    # 🔁 CATEGORY LOOP
    for cat in list(amounts.keys()):
        mask = lower_cat == cat
        processed_indices = processed_indices | mask

        amount = amounts[cat]
        if amount == 0:
            continue

        subset = df.loc[mask].copy()

        if subset.empty:
            continue

        # 🔑 SPLIT LOGIC
        fixed = subset[subset[col_name] <= 1].copy()
        adjustable = subset[subset[col_name] > 1].copy()

        fixed_total = fixed[col_name].sum()
        adjustable_total = adjustable[col_name].sum()

        remaining = amount - fixed_total

        if adjustable_total == 0:
            return f"No adjustable values (>1) in category '{cat}'"

        if remaining < 0:
            return f"Fixed values exceed amount in category '{cat}'"

        # Assign fixed values (unchanged)
        df.loc[fixed.index, "Adjustment Value"] = fixed[col_name]

        # Adjust others
        df.loc[adjustable.index, "Adjustment Value"] = (
            adjustable[col_name] / adjustable_total
        ) * remaining

        df.loc[adjustable.index, "Adjustment Value"] = df.loc[adjustable.index, "Adjustment Value"].round(2)

        # Fix rounding
        diff_remainder = amount - df.loc[mask, "Adjustment Value"].sum()
        if diff_remainder != 0:
            last_idx = adjustable.index[-1]
            df.loc[last_idx, "Adjustment Value"] += diff_remainder

    # 🔁 OTHERS
    others_mask = processed_indices == False

    if others_amount != 0:
        subset = df.loc[others_mask].copy()

        if subset.empty:
            return "No items left for 'Others'"

        fixed = subset[subset[col_name] <= 1].copy()
        adjustable = subset[subset[col_name] > 1].copy()

        fixed_total = fixed[col_name].sum()
        adjustable_total = adjustable[col_name].sum()

        remaining = others_amount - fixed_total

        if adjustable_total == 0:
            return "No adjustable values (>1) in Others"

        if remaining < 0:
            return "Fixed values exceed Others amount"

        df.loc[fixed.index, "Adjustment Value"] = fixed[col_name]

        df.loc[adjustable.index, "Adjustment Value"] = (
            adjustable[col_name] / adjustable_total
        ) * remaining

        df.loc[adjustable.index, "Adjustment Value"] = df.loc[adjustable.index, "Adjustment Value"].round(2)

        diff_remainder = others_amount - df.loc[others_mask, "Adjustment Value"].sum()
        if diff_remainder != 0:
            last_idx = adjustable.index[-1]
            df.loc[last_idx, "Adjustment Value"] += diff_remainder

    # ✅ DIFFERENCE COLUMN
    df["Difference"] = df[col_name] - df["Adjustment Value"]

    # Save output
    output_path = os.path.join(UPLOAD_FOLDER, "adjusted_" + file.filename)

    if file.filename.lower().endswith('.csv'):
        df.to_csv(output_path, index=False)
    else:
        df.to_excel(output_path, index=False)

    return send_file(output_path, as_attachment=True)


if __name__ == "__main__":
    app.run(debug=True)