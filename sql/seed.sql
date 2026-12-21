CREATE TABLE stores (
    store_id VARCHAR(3) NOT NULL PRIMARY KEY,
    store_name VARCHAR(100) NOT NULL
);

CREATE TABLE sales_lines (
    sale_line_id INTEGER NOT NULL PRIMARY KEY,
    store_id VARCHAR(3) NOT NULL REFERENCES stores (store_id),
    sold_on DATE NOT NULL,
    quantity INTEGER NOT NULL CHECK (quantity > 0),
    status VARCHAR(10) NOT NULL CHECK (status IN ('completed', 'canceled'))
);

CREATE TABLE return_events (
    return_id INTEGER NOT NULL PRIMARY KEY,
    sale_line_id INTEGER NOT NULL REFERENCES sales_lines (sale_line_id),
    returned_on DATE NOT NULL,
    quantity INTEGER NOT NULL CHECK (quantity > 0),
    status VARCHAR(10) NOT NULL CHECK (status IN ('accepted', 'pending'))
);

INSERT INTO stores (store_id, store_name) VALUES
    ('SEA', 'Seattle Downtown'),
    ('BOS', 'Boston Back Bay'),
    ('CHI', 'Chicago Loop'),
    ('AUS', 'Austin Central'),
    ('DEN', 'Denver Union Station');

INSERT INTO sales_lines (sale_line_id, store_id, sold_on, quantity, status) VALUES
    (101, 'SEA', '2026-03-04', 100, 'completed'),
    (102, 'SEA', '2026-03-15', 100, 'completed'),
    (103, 'SEA', '2026-02-28', 100, 'completed'),
    (104, 'SEA', '2026-03-20', 100, 'canceled'),
    (201, 'BOS', '2026-03-01', 50, 'completed'),
    (202, 'BOS', '2026-03-07', 50, 'completed'),
    (301, 'CHI', '2026-03-12', 100, 'completed'),
    (302, 'CHI', '2026-04-01', 100, 'completed'),
    (401, 'AUS', '2026-03-25', 40, 'completed');

INSERT INTO return_events (return_id, sale_line_id, returned_on, quantity, status) VALUES
    (1, 101, '2026-03-09', 15, 'accepted'),
    (2, 101, '2026-03-12', 25, 'accepted'),
    (3, 102, '2026-03-31', 20, 'accepted'),
    (4, 102, '2026-03-21', 10, 'pending'),
    (5, 102, '2026-04-01', 10, 'accepted'),
    (6, 103, '2026-03-03', 50, 'accepted'),
    (7, 201, '2026-03-01', 20, 'accepted'),
    (8, 301, '2026-03-19', 19, 'accepted'),
    (9, 401, '2026-03-29', 10, 'accepted');
