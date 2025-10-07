from src.cvat_integration.storage.xml_storage import XMLStorage

# Пример использования
if __name__ == "__main__":
    storage = XMLStorage()
    storage.update_task(1, "in_progress", 50, "user1")
    print("Tasks:", storage.get_all_tasks())
