/// What the user reads for each code the services answer with: the backend
/// sends stable codes, never sentences.
const Map<String, String> errorTexts = {
  'INVALID_CREDENTIALS': 'Correo o contraseña incorrectos.',
  'USER_INACTIVE': 'Tu usuario está inactivo. Pide al administrador que lo active.',
  'CODE_UNKNOWN': 'El código no es de ninguna ubicación ni producto.',
  'CODE_TAKEN': 'Ese código ya lo tiene otro producto.',
  'PRODUCT_NOT_FOUND': 'Ese producto no existe.',
  'LOCATION_NOT_FOUND': 'Esa ubicación no existe en este almacén.',
  'NO_INITIAL_LOAD': 'VENDER todavía no envió la carga inicial de este almacén: el recorrido empieza cuando llegue.',
  'QUANTITY_REQUIRED': 'Escribe la cantidad encontrada.',
  'SURPLUS_NOT_CONFIRMED': 'La cantidad pasa lo que falta ubicar: confírmala como diferencia.',
  'MORE_THAN_FOUND': 'Es más de lo que se registró en esa ubicación.',
  'STOCK_NOT_HERE': 'La ubicación ya no tiene esa cantidad: salió con una orden o se movió.',
  'EXCEEDS_CAPACITY': 'No cabe tanto en esa ubicación.',
  'SAME_LOCATION': 'Es la misma ubicación.',
  'VEHICLE_NOT_FOUND': 'Ese vehículo no existe o no es de esta instalación.',
  'WAREHOUSE_NOT_FOUND': 'Ese almacén no existe.',
  'DESIGN_NOT_ALLOWED': 'Tu usuario no puede hacer eso.',
};

/// The text of an error code, or the fallback when it has none.
String errorText(String? code, String fallback) => errorTexts[code] ?? fallback;
