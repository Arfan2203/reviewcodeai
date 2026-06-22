import java.sql.*;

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
}
