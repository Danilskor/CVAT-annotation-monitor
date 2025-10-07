from src.cvat_integration.api_client.client import CVATClient

# Пример использования
if __name__ == "__main__":
    client = CVATClient()
    projects = client.get_projects()
    print("Projects:", projects)
