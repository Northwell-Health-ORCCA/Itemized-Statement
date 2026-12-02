import time

from loguru import logger
from selenium.common import NoSuchElementException, TimeoutException
from selenium.webdriver.common.action_chains import ActionChains
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait

from db.exceptions import ApplicationException, BusinessException
from pages.modals.modal import Modal


class BasePage:
    def __init__(self, driver):
        self.driver = driver
        
        self.modal = Modal(self.driver)
        
    def clear_and_send_keys(self, element, text):
        element.clear()
        element.send_keys(text)

    def _open_listbox_menu(self, listbox_open):
        try:
            wait = WebDriverWait(self.driver, 1)
            wait.until(EC.element_to_be_clickable(listbox_open)).click()
            logger.debug('Listbox menu opened.')
        except Exception as e:  # noqa: BLE001
            logger.error(f'Failed to open listbox menu: {e}')
            raise ApplicationException(f'Failed to open listbox menu: {e}')

    def _is_view_listbox_present(self, listbox_element):
        try:
            wait = WebDriverWait(self.driver, 5)
            wait.until(EC.presence_of_element_located(listbox_element))
            logger.debug('Listbox is present.')
            return True
        except Exception as e:  # noqa: BLE001
            logger.warning(f'Listbox is not present: {e}')
            raise ApplicationException(f'Listbox is not present: {e}')

    def _get_listbox_options(
            self, 
            listbox_open, #element to open the listbox
            listbox_element, #base element for detection
            current_selection_element, #element showing the current selection
            listbox_options_element #parent element containing the listbox options
            ):
        if not self._is_view_listbox_present(listbox_element):
            self._open_listbox_menu(listbox_open)

        parent_div = self.driver.find_element(*listbox_options_element)
        hidden_div = parent_div.find_elements(By.CLASS_NAME, "rcm-select-hidden-div")
        child_divs = hidden_div[0].find_elements(By.TAG_NAME, "div") if hidden_div else []
        listbox_options = [child.get_attribute('textContent') for child in child_divs] 
        logger.debug(f'View options retrieved: {listbox_options}')
    

        current_selection = self.driver.find_element(*current_selection_element).get_attribute("textContent")
        
        logger.debug(f'Current selection: {current_selection}')

        return current_selection, listbox_options

    def change_option_in_listbox(
            self, 
            target_name: str, 
            listbox_open, #element to open the listbox
            listbox_element, #base element for detection
            current_selection_element, #element showing the current selection
            listbox_options_element #parent element containing the listbox options
            ):
        current_selection, listbox_options = self._get_listbox_options(
            listbox_open, 
            listbox_element, 
            current_selection_element, 
            listbox_options_element
            )

        selected_view = current_selection
        # get the index of the currently selected view
        selected_index = None
        for i, option in enumerate(listbox_options):
            if selected_view in option:
                selected_index = i
                break
        
        # find the item in the list that contains the target view name
        target_index = None
        for i, option in enumerate(listbox_options):
            if target_name in option:
                target_index = i
                break
        
        if target_index is None or selected_index is None:
            logger.error(f"Target option '{target_name}' not found in list of options.")
            raise ApplicationException(f"Target option '{target_name}' not found in list of options.")
        
        actions = ActionChains(self.driver)
        difference = target_index - selected_index
        presses = abs(difference)
        self._open_listbox_menu(listbox_open)
        listbox_element_obj = self.driver.find_element(*listbox_open)

        key_to_send = "\ue015" if difference > 0 else "\ue013"   

        for _ in range(presses):  
            listbox_element_obj.send_keys(key_to_send)  
            time.sleep(0.35)  # give the UI time to register/update each press
        
        listbox_element_obj.send_keys(Keys.ENTER)

        actions.send_keys(Keys.ENTER)
        actions.perform()
        logger.info(f"Listbox option changed to '{target_name}'.")
