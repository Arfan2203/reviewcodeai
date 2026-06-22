import sqlite3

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
print(get_user(user_id))
