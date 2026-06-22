function loginUser(username, password) {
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

const secretKey = "sk_live_123456789";
