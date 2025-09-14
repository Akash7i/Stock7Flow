from flask import Flask, render_template, request, redirect, url_for, flash, send_file, jsonify
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy.exc import IntegrityError
import pandas as pd
import io
import os
from datetime import datetime

app = Flask(__name__)
app.secret_key = "change_this_secret_for_prod"


basedir = os.path.abspath(os.path.dirname(__file__))
db_path = os.path.join(basedir, "inventory.db")
app.config["SQLALCHEMY_DATABASE_URI"] = f"sqlite:///{db_path}"
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False

db = SQLAlchemy(app)

class Product(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), unique=True, nullable=False)
    price = db.Column(db.Float, nullable=False, default=0.0)
    qty = db.Column(db.Integer, nullable=False, default=0)
    reorder_level = db.Column(db.Integer, nullable=False, default=10)

    def to_dict(self):
        return {
            "id": self.id,
            "name": self.name,
            "price": self.price,
            "qty": self.qty,
            "reorder_level": self.reorder_level
        }

# -------------------------
# Helper: Seed Sample Data
# -------------------------
def seed_sample_data():
    if Product.query.first() is None:
        sample = [
            Product(name="Maggi (Pack)", price=10.0, qty=40, reorder_level=10),
            Product(name="Bath Soap", price=25.0, qty=100, reorder_level=20),
            Product(name="Paracetamol (10tabs)", price=30.0, qty=50, reorder_level=10),
            Product(name="Rice 5kg", price=350.0, qty=20, reorder_level=5),
            Product(name="Toothpaste", price=60.0, qty=30, reorder_level=10),
        ]
        db.session.bulk_save_objects(sample)
        db.session.commit()

# -------------------------
# Routes
# -------------------------
@app.route("/")
def dashboard():
    products = Product.query.order_by(Product.name).all()
    low_stock = [p for p in products if p.qty <= p.reorder_level]
    labels = [p.name for p in products]
    data_qty = [p.qty for p in products]
    return render_template(
        "dashboard.html",
        products=products,
        low_stock=low_stock,
        chart_labels=labels,
        chart_data=data_qty
    )

@app.route("/products", methods=["GET", "POST"])
def products_page():
    if request.method == "POST":
        name = (request.form.get("name") or "").strip()
        try:
            price = float(request.form.get("price") or 0)
        except ValueError:
            price = 0.0
        try:
            qty = int(request.form.get("qty") or 0)
        except ValueError:
            qty = 0
        try:
            reorder = int(request.form.get("reorder_level") or 10)
        except ValueError:
            reorder = 10

        if not name:
            flash("Product name is required.", "danger")
            return redirect(url_for("products_page"))

        new_p = Product(name=name, price=price, qty=qty, reorder_level=reorder)
        try:
            db.session.add(new_p)
            db.session.commit()
            flash(f"Product '{name}' added.", "success")
        except IntegrityError:
            db.session.rollback()
            flash("Product with same name already exists.", "warning")
        return redirect(url_for("products_page"))

    all_products = Product.query.order_by(Product.name).all()
    return render_template("products.html", products=all_products)

@app.route("/product/edit/<int:pid>", methods=["GET", "POST"])
def edit_product(pid):
    p = Product.query.get_or_404(pid)

    if request.method == "POST":
        action = request.form.get("action")

        # Case 1: Add stock only
        if action == "add_qty":
            try:
                add_qty = int(request.form.get("add_qty") or 0)
            except ValueError:
                add_qty = 0
            if add_qty > 0:
                p.qty += add_qty
                db.session.commit()
                flash(f"Added {add_qty} units to {p.name}.", "success")
            else:
                flash("Invalid quantity.", "warning")
            return redirect(url_for("products_page"))

        # Case 2: Full edit
        elif action == "edit_all":
            p.name = (request.form.get("name") or "").strip()
            try:
                p.price = float(request.form.get("price") or 0)
            except ValueError:
                p.price = 0.0
            try:
                p.qty = int(request.form.get("qty") or 0)
            except ValueError:
                p.qty = 0
            try:
                p.reorder_level = int(request.form.get("reorder_level") or 10)
            except ValueError:
                p.reorder_level = 10

            try:
                db.session.commit()
                flash("Product updated.", "success")
            except IntegrityError:
                db.session.rollback()
                flash("Error updating product (maybe duplicate name).", "danger")
            return redirect(url_for("products_page"))

    return render_template("edit_product.html", p=p)

@app.route("/product/delete/<int:pid>", methods=["POST"])
def delete_product(pid):
    p = Product.query.get_or_404(pid)
    db.session.delete(p)
    db.session.commit()
    flash("Product deleted.", "info")
    return redirect(url_for("products_page"))

@app.route("/billing", methods=["GET", "POST"])
def billing():
    products = Product.query.order_by(Product.name).all()
    bill_items = []
    total = 0

    if request.method == "POST":
        for p in products:
            field = f"qty_{p.id}"
            if field in request.form:
                try:
                    sold_qty = int(request.form.get(field) or 0)
                except ValueError:
                    sold_qty = 0

                if sold_qty > 0:
                    if sold_qty > p.qty:
                        flash(f"Not enough stock for {p.name}. Available: {p.qty}", "warning")
                    else:
                        p.qty -= sold_qty
                        bill_items.append({
                            "name": p.name,
                            "qty": sold_qty,
                            "price": p.price,
                            "subtotal": sold_qty * p.price
                        })
                        total += sold_qty * p.price
        db.session.commit()

        if not bill_items:
            flash("No items sold.", "info")

    return render_template(
        "billing.html",
        products=products,
        bill_items=bill_items,
        total=total,
        store_name="7 Store",
        store_address="Ganapathy, Coimbatore",
        now=datetime.now()
    )

@app.route("/export")
def export_csv():
    products = Product.query.order_by(Product.name).all()
    df = pd.DataFrame([p.to_dict() for p in products])
    buf = io.StringIO()
    df.to_csv(buf, index=False)
    buf.seek(0)
    return send_file(
        io.BytesIO(buf.getvalue().encode('utf-8')),
        mimetype="text/csv",
        as_attachment=True,
        download_name="stock_export.csv"
    )

@app.route("/api/products")
def api_products():
    products = Product.query.order_by(Product.name).all()
    return jsonify([p.to_dict() for p in products])

# -------------------------
# Ensure DB & Seed Data before running
# -------------------------
with app.app_context():
    db.create_all()
    seed_sample_data()

# -------------------------
# Run App
# -------------------------
if __name__ == "__main__":
    # ✅ Run on 0.0.0.0 so mobile can connect (same Wi-Fi)
    app.run(host="0.0.0.0", port=5000, debug=True)
