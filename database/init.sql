
CREATE DATABASE IF NOT EXISTS shoe_store
    CHARACTER SET utf8mb4
    COLLATE utf8mb4_unicode_ci;

USE shoe_store;

CREATE TABLE IF NOT EXISTS categories (
    id INT AUTO_INCREMENT PRIMARY KEY,
    name VARCHAR(100) NOT NULL UNIQUE,
    description TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS products (
    id INT AUTO_INCREMENT PRIMARY KEY,
    name VARCHAR(200) NOT NULL,
    price DECIMAL(12, 2) NOT NULL,
    stock INT NOT NULL DEFAULT 0,
    image_url VARCHAR(500),
    description TEXT,
    category_id INT NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        ON UPDATE CURRENT_TIMESTAMP,
    CONSTRAINT fk_products_categories
        FOREIGN KEY (category_id)
        REFERENCES categories(id)
        ON DELETE RESTRICT
        ON UPDATE CASCADE,
    CONSTRAINT chk_product_price CHECK (price >= 0),
    CONSTRAINT chk_product_stock CHECK (stock >= 0)
);

CREATE TABLE IF NOT EXISTS product_variants (
    id INT AUTO_INCREMENT PRIMARY KEY,
    product_id INT NOT NULL,
    size VARCHAR(20) NOT NULL,
    stock INT NOT NULL DEFAULT 0,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        ON UPDATE CURRENT_TIMESTAMP,
    CONSTRAINT uq_product_variant_size UNIQUE (product_id, size),
    CONSTRAINT fk_product_variants_products
        FOREIGN KEY (product_id)
        REFERENCES products(id)
        ON DELETE RESTRICT
        ON UPDATE CASCADE,
    CONSTRAINT chk_product_variant_stock CHECK (stock >= 0)
);

CREATE TABLE IF NOT EXISTS inventory_adjustments (
    operation_id VARCHAR(100) PRIMARY KEY,
    direction VARCHAR(10) NOT NULL,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT chk_inventory_adjustment_direction
        CHECK (direction IN ('ADD', 'SUBTRACT'))
);

CREATE TABLE IF NOT EXISTS inventory_adjustment_items (
    operation_id VARCHAR(100) NOT NULL,
    variant_id INT NOT NULL,
    product_id INT NOT NULL,
    size VARCHAR(20) NOT NULL,
    product_name VARCHAR(200) NOT NULL,
    quantity INT NOT NULL,
    unit_price DECIMAL(12, 2) NOT NULL,
    PRIMARY KEY (operation_id, variant_id),
    CONSTRAINT fk_inventory_adjustment_items_operation
        FOREIGN KEY (operation_id)
        REFERENCES inventory_adjustments(operation_id)
        ON DELETE CASCADE
        ON UPDATE CASCADE,
    CONSTRAINT chk_inventory_adjustment_quantity CHECK (quantity > 0)
);

CREATE TABLE IF NOT EXISTS orders (
    id INT AUTO_INCREMENT PRIMARY KEY,
    customer_name VARCHAR(200) NOT NULL,
    phone VARCHAR(30) NOT NULL,
    email VARCHAR(254) NOT NULL,
    shipping_address VARCHAR(500) NOT NULL,
    total_amount DECIMAL(12, 2) NOT NULL,
    status VARCHAR(20) NOT NULL DEFAULT 'PENDING',
    payment_method VARCHAR(20) NOT NULL DEFAULT 'COD',
    payment_status VARCHAR(20) NOT NULL DEFAULT 'UNPAID',
    customer_code VARCHAR(40) NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        ON UPDATE CURRENT_TIMESTAMP,
    CONSTRAINT chk_order_total_amount CHECK (total_amount >= 0),
    CONSTRAINT chk_order_status CHECK (
        status IN (
            'PENDING',
            'CONFIRMED',
            'PROCESSING',
            'SHIPPING',
            'DELIVERED',
            'CANCELLED'
        )
    ),
    CONSTRAINT chk_order_payment_method CHECK (
        payment_method IN ('COD', 'MOMO')
    ),
    CONSTRAINT chk_order_payment_status CHECK (
        payment_status IN ('UNPAID', 'PENDING', 'PAID', 'FAILED')
    ),
    INDEX idx_orders_status_created (status, created_at)
);

CREATE TABLE IF NOT EXISTS order_items (
    id INT AUTO_INCREMENT PRIMARY KEY,
    order_id INT NOT NULL,
    product_id INT NOT NULL,
    variant_id INT NOT NULL,
    size VARCHAR(20) NOT NULL,
    product_name VARCHAR(200) NOT NULL,
    quantity INT NOT NULL,
    unit_price DECIMAL(12, 2) NOT NULL,
    subtotal DECIMAL(12, 2) NOT NULL,
    CONSTRAINT fk_order_items_orders
        FOREIGN KEY (order_id)
        REFERENCES orders(id)
        ON DELETE CASCADE
        ON UPDATE CASCADE,
    CONSTRAINT fk_order_items_products
        FOREIGN KEY (product_id)
        REFERENCES products(id)
        ON DELETE RESTRICT
        ON UPDATE CASCADE,
    CONSTRAINT fk_order_items_variants
        FOREIGN KEY (variant_id)
        REFERENCES product_variants(id)
        ON DELETE RESTRICT
        ON UPDATE CASCADE,
    CONSTRAINT chk_order_item_quantity CHECK (quantity > 0),
    CONSTRAINT chk_order_item_unit_price CHECK (unit_price >= 0),
    CONSTRAINT chk_order_item_subtotal CHECK (subtotal >= 0),
    INDEX idx_order_items_order (order_id)
);

CREATE TABLE IF NOT EXISTS order_status_history (
    id INT AUTO_INCREMENT PRIMARY KEY,
    order_id INT NOT NULL,
    previous_status VARCHAR(20),
    new_status VARCHAR(20) NOT NULL,
    changed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_order_status_history_orders
        FOREIGN KEY (order_id)
        REFERENCES orders(id)
        ON DELETE CASCADE
        ON UPDATE CASCADE,
    INDEX idx_order_status_history_order (order_id, id)
);

INSERT IGNORE INTO categories (name, description)
VALUES
    ('Sneaker', 'Giay the thao'),
    ('Running', 'Giay chay bo'),
    ('Formal', 'Giay cong so'),
    ('Lifestyle', 'Giay thuong ngay'),
    ('Basketball', 'Giay bong ro');

-- Mau du lieu giay Nike/giay the thao dung cho storefront.
-- Su dung NOT EXISTS de du lieu khong bi lap khi khoi tao database nhieu lan.
INSERT INTO products (name, price, stock, image_url, description, category_id)
SELECT 'Nike Air Max Dn', 3690000, 0,
       '/storage/images/products/product-001-1.png',
       'Phien ban Air Max the thao, dem hoi em va phoi canh sanh dieu.',
       id
FROM categories WHERE name = 'Sneaker'
  AND NOT EXISTS (SELECT 1 FROM products WHERE name = 'Nike Air Max Dn');

INSERT INTO products (name, price, stock, image_url, description, category_id)
SELECT 'Nike Zoom Vomero 5', 4290000, 0,
       '/storage/images/products/product-002-1.png',
       'Phoi mau retro, ho tro an toan cho chay bo va di lau ngay.',
       id
FROM categories WHERE name = 'Running'
  AND NOT EXISTS (SELECT 1 FROM products WHERE name = 'Nike Zoom Vomero 5');

INSERT INTO products (name, price, stock, image_url, description, category_id)
SELECT 'Nike Air Force 1 07', 2890000, 0,
       '/storage/images/products/product-003-1.png',
       'Huyen thoai sneaker da tron kinh dien, de phoi voi moi trang phuc.',
       id
FROM categories WHERE name = 'Lifestyle'
  AND NOT EXISTS (SELECT 1 FROM products WHERE name = 'Nike Air Force 1 07');

INSERT INTO products (name, price, stock, image_url, description, category_id)
SELECT 'Nike Dunk Low Retro', 3190000, 0,
       '/storage/images/products/product-004-1.png',
       'Dunk Low co tren dai kinh dien voi phoi mau xanh trang.',
       id
FROM categories WHERE name = 'Sneaker'
  AND NOT EXISTS (SELECT 1 FROM products WHERE name = 'Nike Dunk Low Retro');

INSERT INTO products (name, price, stock, image_url, description, category_id)
SELECT 'Nike Pegasus 41', 3890000, 0,
       '/storage/images/products/product-005-1.png',
       'Giay chay bo can bang giua dem phan hoi va do on dinh.',
       id
FROM categories WHERE name = 'Running'
  AND NOT EXISTS (SELECT 1 FROM products WHERE name = 'Nike Pegasus 41');

INSERT INTO products (name, price, stock, image_url, description, category_id)
SELECT 'Nike Sabrina 2', 3490000, 0,
       '/storage/images/products/product-006-1.png',
       'Giay bong ro nhe, giu chan va an toan khi doi huong nhanh.',
       id
FROM categories WHERE name = 'Basketball'
  AND NOT EXISTS (SELECT 1 FROM products WHERE name = 'Nike Sabrina 2');

INSERT INTO products (name, price, stock, image_url, description, category_id)
SELECT 'Nike Air Jordan 1 Low', 3990000, 0,
       '/storage/images/products/product-007-1.png',
       'Air Jordan 1 Low mang phong cach bong ro voi phoi mau basic.',
       id
FROM categories WHERE name = 'Sneaker'
  AND NOT EXISTS (SELECT 1 FROM products WHERE name = 'Nike Air Jordan 1 Low');

INSERT INTO products (name, price, stock, image_url, description, category_id)
SELECT 'Nike Court Vision Mid', 2390000, 0,
       '/storage/images/products/product-008-1.png',
       'Thiet ke co dien lay cam hung tu giay san sanh dieu.',
       id
FROM categories WHERE name = 'Lifestyle'
  AND NOT EXISTS (SELECT 1 FROM products WHERE name = 'Nike Court Vision Mid');

INSERT INTO products (name, price, stock, image_url, description, category_id)
SELECT 'Nike Invincible 3', 4790000, 0,
       '/storage/images/products/product-009-1.png',
       'Lot dem ZoomX day dan giup di chay co long duong tro nen em ai.',
       id
FROM categories WHERE name = 'Running'
  AND NOT EXISTS (SELECT 1 FROM products WHERE name = 'Nike Invincible 3');

INSERT INTO products (name, price, stock, image_url, description, category_id)
SELECT 'Nike Blazer Mid 77', 3090000, 0,
       '/storage/images/products/product-010-1.png',
       'Co cao retro, than giay da ben va de phoi do hang ngay.',
       id
FROM categories WHERE name = 'Lifestyle'
  AND NOT EXISTS (SELECT 1 FROM products WHERE name = 'Nike Blazer Mid 77');

INSERT INTO products (name, price, stock, image_url, description, category_id)
SELECT 'Nike LeBron XXI', 5290000, 0,
       '/storage/images/products/product-011-1.png',
       'Cau truc ho tro, phan hoi tot va bao ve chan khi thi dau.',
       id
FROM categories WHERE name = 'Basketball'
  AND NOT EXISTS (SELECT 1 FROM products WHERE name = 'Nike LeBron XXI');

INSERT INTO products (name, price, stock, image_url, description, category_id)
SELECT 'Nike Free Metcon 6', 3790000, 0,
       '/storage/images/products/product-012-1.png',
       'Da nang cho gym, lift va cac bai cardio cuong do cao.',
       id
FROM categories WHERE name = 'Sneaker'
  AND NOT EXISTS (SELECT 1 FROM products WHERE name = 'Nike Free Metcon 6');

INSERT INTO products (name, price, stock, image_url, description, category_id)
SELECT 'Nike Revolution 7', 1890000, 0,
       '/storage/images/products/product-013-1.png',
       'Giay chay bo nhe, on dinh va hop muc gia de bat dau.',
       id
FROM categories WHERE name = 'Running'
  AND NOT EXISTS (SELECT 1 FROM products WHERE name = 'Nike Revolution 7');

INSERT INTO products (name, price, stock, image_url, description, category_id)
SELECT 'Nike V2K Run', 3390000, 0,
       '/storage/images/products/product-014-1.png',
       'Ngoai hinh the thao the ky, ton vinh kien truc sneaker co dien.',
       id
FROM categories WHERE name = 'Lifestyle'
  AND NOT EXISTS (SELECT 1 FROM products WHERE name = 'Nike V2K Run');

INSERT INTO products (name, price, stock, image_url, description, category_id)
SELECT 'Nike P-6000', 2990000, 0,
       '/storage/images/products/product-015-1.png',
       'Loi di sneaker nhieu lop voi net hoai niem the thao.',
       id
FROM categories WHERE name = 'Sneaker'
  AND NOT EXISTS (SELECT 1 FROM products WHERE name = 'Nike P-6000');

INSERT INTO products (name, price, stock, image_url, description, category_id)
SELECT 'Nike Giannis Immortality 4', 2690000, 0,
       '/storage/images/products/product-016-1.png',
       'Giay bong ro gia dung tot, bep chan linh hoat va nhe.',
       id
FROM categories WHERE name = 'Basketball'
  AND NOT EXISTS (SELECT 1 FROM products WHERE name = 'Nike Giannis Immortality 4');

INSERT INTO products (name, price, stock, image_url, description, category_id)
SELECT 'Nike Killshot 2', 2590000, 0,
       '/storage/images/products/product-017-1.png',
       'Mau giay tennis lifestyle moc mac, thanh lich va de mac.',
       id
FROM categories WHERE name = 'Lifestyle'
  AND NOT EXISTS (SELECT 1 FROM products WHERE name = 'Nike Killshot 2');

INSERT INTO products (name, price, stock, image_url, description, category_id)
SELECT 'Nike Air Monarch IV', 2290000, 0,
       '/storage/images/products/product-018-1.png',
       'Kieu dang don gian, de mang va ho tro moi ngay.',
       id
FROM categories WHERE name = 'Formal'
  AND NOT EXISTS (SELECT 1 FROM products WHERE name = 'Nike Air Monarch IV');

INSERT INTO products (name, price, stock, image_url, description, category_id)
SELECT 'Nike Structure 25', 3590000, 0,
       '/storage/images/products/product-019-1.png',
       'Ho tro chong te va tran dia on dinh cho chay bo hang ngay.',
       id
FROM categories WHERE name = 'Running'
  AND NOT EXISTS (SELECT 1 FROM products WHERE name = 'Nike Structure 25');

INSERT INTO products (name, price, stock, image_url, description, category_id)
SELECT 'Nike Book 1', 4190000, 0,
       '/storage/images/products/product-020-1.png',
       'Giay bong ro sinh ra cho su giam sat, cam giac chan thap va chac.',
       id
FROM categories WHERE name = 'Basketball'
  AND NOT EXISTS (SELECT 1 FROM products WHERE name = 'Nike Book 1');

-- Them size 39-44 va ton kho cho tat ca san pham mau.
INSERT IGNORE INTO product_variants (product_id, size, stock)
SELECT id, '39', 8 FROM products WHERE name LIKE 'Nike %';
INSERT IGNORE INTO product_variants (product_id, size, stock)
SELECT id, '40', 10 FROM products WHERE name LIKE 'Nike %';
INSERT IGNORE INTO product_variants (product_id, size, stock)
SELECT id, '41', 12 FROM products WHERE name LIKE 'Nike %';
INSERT IGNORE INTO product_variants (product_id, size, stock)
SELECT id, '42', 9 FROM products WHERE name LIKE 'Nike %';
INSERT IGNORE INTO product_variants (product_id, size, stock)
SELECT id, '43', 7 FROM products WHERE name LIKE 'Nike %';
INSERT IGNORE INTO product_variants (product_id, size, stock)
SELECT id, '44', 5 FROM products WHERE name LIKE 'Nike %';

UPDATE products
SET stock = (
    SELECT COALESCE(SUM(product_variant.stock), 0)
    FROM product_variants AS product_variant
    WHERE product_variant.product_id = products.id
)
WHERE name LIKE 'Nike %';

CREATE TABLE IF NOT EXISTS users (
    id INT AUTO_INCREMENT PRIMARY KEY,
    public_code VARCHAR(40) NOT NULL UNIQUE,
    full_name VARCHAR(200) NOT NULL,
    username VARCHAR(50) NOT NULL UNIQUE,
    password_hash VARCHAR(255) NOT NULL,
    role VARCHAR(20) NOT NULL DEFAULT 'CUSTOMER',
    email VARCHAR(254) NOT NULL UNIQUE,
    phone VARCHAR(30),
    address VARCHAR(500),
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        ON UPDATE CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS account_otps (
    id INT AUTO_INCREMENT PRIMARY KEY,
    user_id INT NOT NULL,
    purpose VARCHAR(24) NOT NULL,
    target_email VARCHAR(254) NOT NULL,
    code_hash CHAR(64) NOT NULL,
    attempts TINYINT UNSIGNED NOT NULL DEFAULT 0,
    expires_at DATETIME NOT NULL,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    consumed_at DATETIME NULL,
    CONSTRAINT fk_account_otps_users
        FOREIGN KEY (user_id)
        REFERENCES users(id)
        ON DELETE CASCADE
        ON UPDATE CASCADE,
    INDEX idx_account_otps_user_purpose (user_id, purpose, created_at),
    INDEX idx_account_otps_email_purpose (target_email, purpose, created_at)
);

CREATE TABLE IF NOT EXISTS user_email_aliases (
    id INT AUTO_INCREMENT PRIMARY KEY,
    user_id INT NOT NULL,
    email VARCHAR(254) NOT NULL,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_user_email_aliases_users
        FOREIGN KEY (user_id)
        REFERENCES users(id)
        ON DELETE CASCADE
        ON UPDATE CASCADE,
    CONSTRAINT uq_user_email_aliases_email UNIQUE (email),
    INDEX idx_user_email_aliases_user (user_id)
);

SELECT * FROM categories;
SELECT * FROM products;
