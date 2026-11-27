import pytest
from datetime import date, timedelta
from app import create_app, db
from app.models import Company, Category, Product, SponsoredPlacement
from app.ranking.helpers import insert_sponsored_placements

# 'app' fixture comes from conftest.py

def test_sponsor_insertion_basic(app):
    """FR-15: Sponsored product appears in slot 1."""
    with app.app_context():
        company = Company(name='Test Co')
        db.session.add(company)
        db.session.commit()
        category = Category(name='Test', company_id=company.company_id)
        db.session.add(category)
        db.session.commit()
        
        products = []
        for i in range(5):
            p = Product(name=f'Product {i}', category_id=category.category_id, composite_score=0.5-i*0.1)
            db.session.add(p)
            products.append(p)
        db.session.commit()
        
        sponsored = [products[3]]  # Sponsor a lower-ranked product
        organic = [p for p in products if p not in sponsored]
        
        results = insert_sponsored_placements(products, sponsored)
        
        assert results[0]['is_sponsored'] == True
        assert results[0]['product'].product_id == products[3].product_id
        # Rest should be organic
        for r in results[1:]:
            assert r['is_sponsored'] == False

def test_sponsor_cap_enforcement(app):
    """NFR-5.6: No more than 1 sponsored per 5 results."""
    with app.app_context():
        company = Company(name='Test Co')
        db.session.add(company)
        db.session.commit()
        category = Category(name='Test', company_id=company.company_id)
        db.session.add(category)
        db.session.commit()
        
        products = []
        for i in range(10):
            p = Product(name=f'Product {i}', category_id=category.category_id, composite_score=1.0-i*0.1)
            db.session.add(p)
            products.append(p)
        db.session.commit()
        
        sponsored = [products[8], products[9]]
        results = insert_sponsored_placements(products, sponsored)
        
        # Check that sponsored items are at most 1 per 5 slots
        for i in range(0, len(results), 5):
            chunk = results[i:i+5]
            sponsor_count = sum(1 for r in chunk if r['is_sponsored'])
            assert sponsor_count <= 1

def test_sponsor_expiry(app):
    """FR-17: Expired sponsorships should not show."""
    with app.app_context():
        company = Company(name='Test Co')
        db.session.add(company)
        db.session.commit()
        category = Category(name='Test', company_id=company.company_id)
        db.session.add(category)
        db.session.commit()
        
        p = Product(name='Sponsored Product', category_id=category.category_id)
        db.session.add(p)
        db.session.commit()
        
        # Expired placement
        sp = SponsoredPlacement(
            product_id=p.product_id,
            slot_position=1,
            start_date=date.today() - timedelta(days=10),
            end_date=date.today() - timedelta(days=1),
            is_active=True
        )
        db.session.add(sp)
        db.session.commit()
        
        from app.ranking.helpers import get_active_sponsored_products
        active = get_active_sponsored_products(category.category_id, Product, SponsoredPlacement)
        assert len(active) == 0

def test_sponsor_active(app):
    """FR-14: Active sponsorship should show."""
    with app.app_context():
        company = Company(name='Test Co')
        db.session.add(company)
        db.session.commit()
        category = Category(name='Test', company_id=company.company_id)
        db.session.add(category)
        db.session.commit()
        
        p = Product(name='Sponsored Product', category_id=category.category_id)
        db.session.add(p)
        db.session.commit()
        
        sp = SponsoredPlacement(
            product_id=p.product_id,
            slot_position=1,
            start_date=date.today() - timedelta(days=1),
            end_date=date.today() + timedelta(days=5),
            is_active=True
        )
        db.session.add(sp)
        db.session.commit()
        
        from app.ranking.helpers import get_active_sponsored_products
        active = get_active_sponsored_products(category.category_id, Product, SponsoredPlacement)
        assert len(active) == 1


def test_sponsor_slot_position_respected(app):
    """A sponsor with target slot_position=6 lands in capped slot 6, not slot 1."""
    with app.app_context():
        company = Company(name='Slot Co')
        db.session.add(company)
        db.session.commit()
        category = Category(name='Slotted', company_id=company.company_id)
        db.session.add(category)
        db.session.commit()

        products = []
        for i in range(10):
            p = Product(name=f'Product {i}', category_id=category.category_id, composite_score=1.0 - i * 0.05)
            db.session.add(p)
            products.append(p)
        db.session.commit()

        sponsor = products[7]
        sponsor.slot_position = 6  # desired target slot
        results = insert_sponsored_placements(products, [sponsor], slots_per_group=5)

        sponsor_positions = [r['position'] for r in results if r['is_sponsored']]
        assert sponsor_positions == [6]
        assert results[5]['is_sponsored'] is True
        assert results[5]['product'].product_id == sponsor.product_id
        # Position 1 must be organic, not the sponsor.
        assert results[0]['is_sponsored'] is False


def test_sponsor_no_overflow_when_organics_exhausted(app):
    """Leftover sponsors are not appended once organic results run out (no S,O,O,O,S)."""
    with app.app_context():
        company = Company(name='Overflow Co')
        db.session.add(company)
        db.session.commit()
        category = Category(name='Narrow', company_id=company.company_id)
        db.session.add(category)
        db.session.commit()

        products = []
        for i in range(5):
            p = Product(name=f'Product {i}', category_id=category.category_id, composite_score=1.0 - i * 0.1)
            db.session.add(p)
            products.append(p)
        db.session.commit()

        # 3 organics, 2 sponsors, both wanting the front.
        sponsored = [products[3], products[4]]
        results = insert_sponsored_placements(products, sponsored, slots_per_group=5)

        # Never more than 1 sponsor per group of 5.
        for i in range(0, len(results), 5):
            chunk = results[i:i + 5]
            assert sum(1 for r in chunk if r['is_sponsored']) <= 1
        # The second sponsor must not be appended at the tail.
        assert results[-1]['is_sponsored'] is False
        # All 3 organics are present.
        organic_ids = {r['product'].product_id for r in results if not r['is_sponsored']}
        assert organic_ids == {products[0].product_id, products[1].product_id, products[2].product_id}
