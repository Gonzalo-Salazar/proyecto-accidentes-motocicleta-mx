-- =====================================================================
-- Base de datos: seguridad_motos
-- Proyecto: Seguridad vial para motociclistas (Meta 4.1)
-- Motor: MySQL 8 / MariaDB 10.x (InnoDB, utf8mb4)
--
-- Bloques:
--   A. Geografía                 estado, municipio
--   B. Catálogos de accidentes   ubicacion, tipo_accidente, causa_accidente,
--                                superficie, clase_accidente, sexo, aliento,
--                                tipo_vehiculo, tipo_persona, condicion_victima
--   C. Accidentes (INEGI ATUS)   accidente, vehiculo_accidente, victima
--   D. Motos y aprendizaje       marca, categoria_moto, modelo_moto,
--                                precio_moto, recurso_aprendizaje
--   E. Vistas para los dashboards v_accidentes, v_motos_actual
--
-- Normalización (hasta 3FN):
--   * Los textos que se repiten (tipo de accidente, causa, sexo...) viven en
--     catálogos y la tabla principal guarda solo su clave.
--   * "zona" (urbana/suburbana) depende de la ubicación, no del accidente,
--     por eso está en la tabla ubicacion.
--   * Las columnas repetidas del archivo original (una por tipo de vehículo,
--     una por tipo de víctima) pasaron a tablas hijas.
--   * Mes, día de la semana y totales de muertos/heridos se calculan en las
--     vistas; no se guardan para no duplicar información.
-- =====================================================================

CREATE DATABASE IF NOT EXISTS seguridad_motos
  CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
USE seguridad_motos;

SET FOREIGN_KEY_CHECKS = 0;
DROP VIEW IF EXISTS v_accidentes;
DROP VIEW IF EXISTS v_motos_actual;
DROP TABLE IF EXISTS victima, vehiculo_accidente, accidente,
  municipio, estado, ubicacion, tipo_accidente, causa_accidente, superficie,
  clase_accidente, sexo, aliento, tipo_vehiculo, tipo_persona,
  condicion_victima, precio_moto, modelo_moto, categoria_moto, marca,
  recurso_aprendizaje;
SET FOREIGN_KEY_CHECKS = 1;

-- ---------------------------------------------------------------------
-- A. GEOGRAFÍA
-- ---------------------------------------------------------------------
CREATE TABLE estado (
  id_estado TINYINT UNSIGNED NOT NULL,              -- clave INEGI (1 a 32)
  nombre    VARCHAR(60) NOT NULL,
  PRIMARY KEY (id_estado),
  UNIQUE KEY uq_estado_nombre (nombre)
) ENGINE=InnoDB;

CREATE TABLE municipio (
  id_estado    TINYINT UNSIGNED NOT NULL,
  id_municipio SMALLINT UNSIGNED NOT NULL,          -- clave INEGI dentro del estado
  nombre       VARCHAR(100) NULL,                   -- se llena con el catálogo del INEGI
  PRIMARY KEY (id_estado, id_municipio),
  CONSTRAINT fk_municipio_estado FOREIGN KEY (id_estado)
    REFERENCES estado (id_estado)
) ENGINE=InnoDB;

-- ---------------------------------------------------------------------
-- B. CATÁLOGOS DE ACCIDENTES
-- ---------------------------------------------------------------------
CREATE TABLE ubicacion (
  id_ubicacion TINYINT UNSIGNED NOT NULL AUTO_INCREMENT,
  descripcion  VARCHAR(60) NOT NULL,
  zona         VARCHAR(10) NOT NULL,                -- Urbana / Suburbana
  PRIMARY KEY (id_ubicacion),
  UNIQUE KEY uq_ubicacion_desc (descripcion)
) ENGINE=InnoDB;

CREATE TABLE tipo_accidente (
  id_tipo_accidente TINYINT UNSIGNED NOT NULL AUTO_INCREMENT,
  descripcion       VARCHAR(60) NOT NULL,
  PRIMARY KEY (id_tipo_accidente),
  UNIQUE KEY uq_tipo_accidente_desc (descripcion)
) ENGINE=InnoDB;

CREATE TABLE causa_accidente (
  id_causa    TINYINT UNSIGNED NOT NULL AUTO_INCREMENT,
  descripcion VARCHAR(60) NOT NULL,
  PRIMARY KEY (id_causa),
  UNIQUE KEY uq_causa_desc (descripcion)
) ENGINE=InnoDB;

CREATE TABLE superficie (
  id_superficie TINYINT UNSIGNED NOT NULL AUTO_INCREMENT,
  descripcion   VARCHAR(30) NOT NULL,
  PRIMARY KEY (id_superficie),
  UNIQUE KEY uq_superficie_desc (descripcion)
) ENGINE=InnoDB;

CREATE TABLE clase_accidente (
  id_clase    TINYINT UNSIGNED NOT NULL AUTO_INCREMENT,
  descripcion VARCHAR(30) NOT NULL,
  PRIMARY KEY (id_clase),
  UNIQUE KEY uq_clase_desc (descripcion)
) ENGINE=InnoDB;

CREATE TABLE sexo (
  id_sexo     TINYINT UNSIGNED NOT NULL AUTO_INCREMENT,
  descripcion VARCHAR(20) NOT NULL,
  PRIMARY KEY (id_sexo),
  UNIQUE KEY uq_sexo_desc (descripcion)
) ENGINE=InnoDB;

CREATE TABLE aliento (
  id_aliento  TINYINT UNSIGNED NOT NULL AUTO_INCREMENT,
  descripcion VARCHAR(20) NOT NULL,
  PRIMARY KEY (id_aliento),
  UNIQUE KEY uq_aliento_desc (descripcion)
) ENGINE=InnoDB;

CREATE TABLE tipo_vehiculo (
  id_tipo_vehiculo TINYINT UNSIGNED NOT NULL AUTO_INCREMENT,
  clave            VARCHAR(20) NOT NULL,            -- nombre de la columna en el CSV
  descripcion      VARCHAR(60) NULL,
  PRIMARY KEY (id_tipo_vehiculo),
  UNIQUE KEY uq_tipo_vehiculo_clave (clave)
) ENGINE=InnoDB;

CREATE TABLE tipo_persona (
  id_tipo_persona TINYINT UNSIGNED NOT NULL AUTO_INCREMENT,
  clave           VARCHAR(10) NOT NULL,
  descripcion     VARCHAR(30) NOT NULL,
  PRIMARY KEY (id_tipo_persona),
  UNIQUE KEY uq_tipo_persona_clave (clave)
) ENGINE=InnoDB;

CREATE TABLE condicion_victima (
  id_condicion TINYINT UNSIGNED NOT NULL AUTO_INCREMENT,
  descripcion  VARCHAR(20) NOT NULL,                -- Muerto / Herido
  PRIMARY KEY (id_condicion),
  UNIQUE KEY uq_condicion_desc (descripcion)
) ENGINE=InnoDB;

-- ---------------------------------------------------------------------
-- C. ACCIDENTES (INEGI ATUS 2025, solo accidentes con motocicleta)
-- ---------------------------------------------------------------------
CREATE TABLE accidente (
  id_accidente      INT UNSIGNED NOT NULL,          -- el mismo id_accidente del CSV limpio
  fecha             DATE NOT NULL,
  hora              TINYINT UNSIGNED NOT NULL,      -- 0 a 23
  minuto            TINYINT UNSIGNED NOT NULL,      -- 0 a 59
  id_estado         TINYINT UNSIGNED NOT NULL,
  id_municipio      SMALLINT UNSIGNED NOT NULL,
  id_ubicacion      TINYINT UNSIGNED NOT NULL,
  id_tipo_accidente TINYINT UNSIGNED NOT NULL,
  id_causa          TINYINT UNSIGNED NOT NULL,
  id_superficie     TINYINT UNSIGNED NOT NULL,
  id_clase          TINYINT UNSIGNED NOT NULL,
  id_sexo           TINYINT UNSIGNED NOT NULL,
  edad              TINYINT UNSIGNED NULL,          -- NULL = no especificada
  id_aliento        TINYINT UNSIGNED NOT NULL,
  PRIMARY KEY (id_accidente),
  KEY idx_accidente_fecha (fecha),
  KEY idx_accidente_hora (hora),
  CONSTRAINT fk_acc_municipio FOREIGN KEY (id_estado, id_municipio)
    REFERENCES municipio (id_estado, id_municipio),
  CONSTRAINT fk_acc_ubicacion FOREIGN KEY (id_ubicacion)
    REFERENCES ubicacion (id_ubicacion),
  CONSTRAINT fk_acc_tipo FOREIGN KEY (id_tipo_accidente)
    REFERENCES tipo_accidente (id_tipo_accidente),
  CONSTRAINT fk_acc_causa FOREIGN KEY (id_causa)
    REFERENCES causa_accidente (id_causa),
  CONSTRAINT fk_acc_superficie FOREIGN KEY (id_superficie)
    REFERENCES superficie (id_superficie),
  CONSTRAINT fk_acc_clase FOREIGN KEY (id_clase)
    REFERENCES clase_accidente (id_clase),
  CONSTRAINT fk_acc_sexo FOREIGN KEY (id_sexo)
    REFERENCES sexo (id_sexo),
  CONSTRAINT fk_acc_aliento FOREIGN KEY (id_aliento)
    REFERENCES aliento (id_aliento)
) ENGINE=InnoDB;

-- Vehículos que participaron en cada accidente (solo cantidades > 0)
CREATE TABLE vehiculo_accidente (
  id_accidente     INT UNSIGNED NOT NULL,
  id_tipo_vehiculo TINYINT UNSIGNED NOT NULL,
  cantidad         TINYINT UNSIGNED NOT NULL,
  PRIMARY KEY (id_accidente, id_tipo_vehiculo),
  CONSTRAINT fk_vehacc_accidente FOREIGN KEY (id_accidente)
    REFERENCES accidente (id_accidente) ON DELETE CASCADE,
  CONSTRAINT fk_vehacc_tipo FOREIGN KEY (id_tipo_vehiculo)
    REFERENCES tipo_vehiculo (id_tipo_vehiculo)
) ENGINE=InnoDB;

-- Muertos y heridos por tipo de persona (solo cantidades > 0)
CREATE TABLE victima (
  id_accidente    INT UNSIGNED NOT NULL,
  id_tipo_persona TINYINT UNSIGNED NOT NULL,
  id_condicion    TINYINT UNSIGNED NOT NULL,
  cantidad        SMALLINT UNSIGNED NOT NULL,
  PRIMARY KEY (id_accidente, id_tipo_persona, id_condicion),
  CONSTRAINT fk_victima_accidente FOREIGN KEY (id_accidente)
    REFERENCES accidente (id_accidente) ON DELETE CASCADE,
  CONSTRAINT fk_victima_persona FOREIGN KEY (id_tipo_persona)
    REFERENCES tipo_persona (id_tipo_persona),
  CONSTRAINT fk_victima_condicion FOREIGN KEY (id_condicion)
    REFERENCES condicion_victima (id_condicion)
) ENGINE=InnoDB;

-- ---------------------------------------------------------------------
-- D. MOTOS (catálogo Italika) Y RECURSOS DE APRENDIZAJE
-- ---------------------------------------------------------------------
CREATE TABLE marca (
  id_marca TINYINT UNSIGNED NOT NULL AUTO_INCREMENT,
  nombre   VARCHAR(40) NOT NULL,
  PRIMARY KEY (id_marca),
  UNIQUE KEY uq_marca_nombre (nombre)
) ENGINE=InnoDB;

CREATE TABLE categoria_moto (
  id_categoria_moto TINYINT UNSIGNED NOT NULL AUTO_INCREMENT,
  nombre            VARCHAR(40) NOT NULL,           -- Trabajo, Motoneta, Chopper...
  PRIMARY KEY (id_categoria_moto),
  UNIQUE KEY uq_categoria_moto_nombre (nombre)
) ENGINE=InnoDB;

-- Características fijas de cada modelo (el precio va aparte, en precio_moto)
CREATE TABLE modelo_moto (
  id_modelo            VARCHAR(20) NOT NULL,        -- código Italika, ej. EM125210106P
  nombre               VARCHAR(80) NOT NULL,
  nombre_comercial     VARCHAR(120) NULL,
  id_marca             TINYINT UNSIGNED NOT NULL,
  id_categoria_moto    TINYINT UNSIGNED NOT NULL,
  lanzamiento          BOOLEAN NULL,
  cilindrada_cc        DECIMAL(7,1) NULL,
  potencia             DECIMAL(7,1) NULL,           -- unidad por confirmar en la ficha
  potencia_rpm         SMALLINT UNSIGNED NULL,
  torque_nm            DECIMAL(7,1) NULL,
  torque_rpm           SMALLINT UNSIGNED NULL,
  velocidad_max_kmh    SMALLINT UNSIGNED NULL,
  rendimiento_km_l     DECIMAL(7,1) NULL,
  tanque_l             DECIMAL(7,1) NULL,
  autonomia_km         SMALLINT UNSIGNED NULL,
  peso_kg              DECIMAL(7,1) NULL,
  carga_max_kg         SMALLINT UNSIGNED NULL,
  altura_asiento_mm    SMALLINT UNSIGNED NULL,
  largo_mm             SMALLINT UNSIGNED NULL,
  ancho_mm             SMALLINT UNSIGNED NULL,
  alto_mm              SMALLINT UNSIGNED NULL,
  distancia_ejes_mm    SMALLINT UNSIGNED NULL,
  tipo_motor           VARCHAR(100) NULL,
  sistema_arranque     VARCHAR(60) NULL,
  suspension_delantera VARCHAR(100) NULL,
  suspension_trasera   VARCHAR(100) NULL,
  frenos_delanteros    VARCHAR(80) NULL,
  frenos_traseros      VARCHAR(80) NULL,
  llanta_delantera     VARCHAR(40) NULL,
  llanta_trasera       VARCHAR(40) NULL,
  url_ficha            VARCHAR(255) NULL,
  PRIMARY KEY (id_modelo),
  CONSTRAINT fk_modelo_marca FOREIGN KEY (id_marca)
    REFERENCES marca (id_marca),
  CONSTRAINT fk_modelo_categoria FOREIGN KEY (id_categoria_moto)
    REFERENCES categoria_moto (id_categoria_moto)
) ENGINE=InnoDB;

-- Un renglón por modelo y fecha de captura: permite comparar precios en el tiempo
CREATE TABLE precio_moto (
  id_precio       INT UNSIGNED NOT NULL AUTO_INCREMENT,
  id_modelo       VARCHAR(20) NOT NULL,
  fecha_captura   DATE NOT NULL,
  precio          DECIMAL(10,2) NOT NULL,
  precio_lista    DECIMAL(10,2) NULL,
  pago_semanal    DECIMAL(8,2) NULL,
  semanas_credito SMALLINT UNSIGNED NULL,
  enganche_pct    DECIMAL(4,1) NULL,
  promocion       BOOLEAN NULL,
  PRIMARY KEY (id_precio),
  UNIQUE KEY uq_precio_modelo_fecha (id_modelo, fecha_captura),
  CONSTRAINT fk_precio_modelo FOREIGN KEY (id_modelo)
    REFERENCES modelo_moto (id_modelo) ON DELETE CASCADE
) ENGINE=InnoDB;

-- Para la pregunta 5 (aprendizaje). Se llena cuando se extraiga esa fuente.
CREATE TABLE recurso_aprendizaje (
  id_recurso    INT UNSIGNED NOT NULL AUTO_INCREMENT,
  titulo        VARCHAR(200) NOT NULL,
  tipo          VARCHAR(40) NULL,                   -- curso, artículo, video...
  tema          VARCHAR(80) NULL,
  fuente        VARCHAR(80) NULL,
  url           VARCHAR(255) NULL,
  fecha_captura DATE NULL,
  PRIMARY KEY (id_recurso),
  UNIQUE KEY uq_recurso_url (url)
) ENGINE=InnoDB;

-- ---------------------------------------------------------------------
-- DATOS FIJOS DE LOS CATÁLOGOS
-- (el cargador en Python agrega con INSERT IGNORE cualquier valor nuevo)
-- ---------------------------------------------------------------------
INSERT INTO estado (id_estado, nombre) VALUES
 (1,'Aguascalientes'),(2,'Baja California'),(3,'Baja California Sur'),
 (4,'Campeche'),(5,'Coahuila de Zaragoza'),(6,'Colima'),(7,'Chiapas'),
 (8,'Chihuahua'),(9,'Ciudad de México'),(10,'Durango'),(11,'Guanajuato'),
 (12,'Guerrero'),(13,'Hidalgo'),(14,'Jalisco'),(15,'México'),
 (16,'Michoacán de Ocampo'),(17,'Morelos'),(18,'Nayarit'),(19,'Nuevo León'),
 (20,'Oaxaca'),(21,'Puebla'),(22,'Querétaro'),(23,'Quintana Roo'),
 (24,'San Luis Potosí'),(25,'Sinaloa'),(26,'Sonora'),(27,'Tabasco'),
 (28,'Tamaulipas'),(29,'Tlaxcala'),(30,'Veracruz de Ignacio de la Llave'),
 (31,'Yucatán'),(32,'Zacatecas');

INSERT INTO ubicacion (descripcion, zona) VALUES
 ('Accidente en intersección','Urbana'),
 ('Accidente en no intersección','Urbana'),
 ('Accidente en carretera estatal','Suburbana'),
 ('Accidentes en otro camino','Suburbana'),
 ('Accidente en camino rural','Suburbana');

INSERT INTO tipo_accidente (descripcion) VALUES
 ('Colisión con motocicleta'),('Volcadura'),('Colisión con objeto fijo'),
 ('Colisión con peatón (atropellamiento)'),('Colisión con vehículo automotor'),
 ('Salida del camino'),('Caída de pasajero'),('Colisión con ciclista'),
 ('Colisión con animal'),('Incendio'),('Colisión con ferrocarril'),('Otro');

INSERT INTO causa_accidente (descripcion) VALUES
 ('Conductor'),('Mala condición del camino'),('Otra'),
 ('Peatón o pasajero'),('Falla del vehículo');

INSERT INTO superficie (descripcion) VALUES ('Pavimentada'),('No Pavimentada');
INSERT INTO clase_accidente (descripcion) VALUES ('Sólo daños'),('No fatal'),('Fatal');
INSERT INTO sexo (descripcion) VALUES ('Hombre'),('Mujer'),('Se fugó');
INSERT INTO aliento (descripcion) VALUES ('Sí'),('No'),('Se ignora');

INSERT INTO tipo_vehiculo (clave) VALUES
 ('automovil'),('campasaj'),('microbus'),('pascamion'),('omnibus'),
 ('tranvia'),('camioneta'),('camion'),('tractor'),('ferrocarril'),
 ('motocicleta'),('bicicleta'),('otro_vehiculo');

INSERT INTO tipo_persona (clave, descripcion) VALUES
 ('cond','Conductor'),('pasa','Pasajero'),('peat','Peatón'),
 ('cicl','Ciclista'),('otro','Otro'),('ne','No especificado');

INSERT INTO condicion_victima (descripcion) VALUES ('Muerto'),('Herido');

-- ---------------------------------------------------------------------
-- E. VISTAS PARA LOS DASHBOARDS
-- ---------------------------------------------------------------------
CREATE VIEW v_accidentes AS
SELECT a.id_accidente,
       a.fecha,
       MONTH(a.fecha) AS mes,
       ELT(WEEKDAY(a.fecha) + 1, 'Lunes','Martes','Miércoles','Jueves',
           'Viernes','Sábado','Domingo') AS dia_semana,
       a.hora,
       a.minuto,
       e.id_estado,
       e.nombre  AS estado,
       m.id_municipio,
       m.nombre  AS municipio,
       u.zona,
       u.descripcion  AS ubicacion,
       ta.descripcion AS tipo_accidente,
       ca.descripcion AS causa,
       su.descripcion AS superficie,
       cl.descripcion AS clase_accidente,
       sx.descripcion AS sexo,
       a.edad,
       al.descripcion AS aliento,
       COALESCE(t.total_muertos, 0) AS total_muertos,
       COALESCE(t.total_heridos, 0) AS total_heridos
FROM accidente a
JOIN estado e           ON e.id_estado = a.id_estado
JOIN municipio m        ON m.id_estado = a.id_estado
                       AND m.id_municipio = a.id_municipio
JOIN ubicacion u        ON u.id_ubicacion = a.id_ubicacion
JOIN tipo_accidente ta  ON ta.id_tipo_accidente = a.id_tipo_accidente
JOIN causa_accidente ca ON ca.id_causa = a.id_causa
JOIN superficie su      ON su.id_superficie = a.id_superficie
JOIN clase_accidente cl ON cl.id_clase = a.id_clase
JOIN sexo sx            ON sx.id_sexo = a.id_sexo
JOIN aliento al         ON al.id_aliento = a.id_aliento
LEFT JOIN (
  SELECT v.id_accidente,
         SUM(CASE WHEN c.descripcion = 'Muerto' THEN v.cantidad ELSE 0 END) AS total_muertos,
         SUM(CASE WHEN c.descripcion = 'Herido' THEN v.cantidad ELSE 0 END) AS total_heridos
  FROM victima v
  JOIN condicion_victima c ON c.id_condicion = v.id_condicion
  GROUP BY v.id_accidente
) t ON t.id_accidente = a.id_accidente;

CREATE VIEW v_motos_actual AS
SELECT mo.id_modelo,
       mo.nombre,
       mo.nombre_comercial,
       ma.nombre AS marca,
       ca.nombre AS categoria,
       mo.cilindrada_cc,
       mo.potencia,
       mo.torque_nm,
       mo.velocidad_max_kmh,
       mo.rendimiento_km_l,
       mo.tanque_l,
       mo.autonomia_km,
       mo.peso_kg,
       mo.carga_max_kg,
       p.fecha_captura,
       p.precio,
       p.precio_lista,
       ROUND((p.precio_lista - p.precio) / p.precio_lista * 100, 1) AS descuento_pct,
       p.pago_semanal,
       p.semanas_credito,
       p.promocion
FROM modelo_moto mo
JOIN marca ma           ON ma.id_marca = mo.id_marca
JOIN categoria_moto ca  ON ca.id_categoria_moto = mo.id_categoria_moto
JOIN precio_moto p      ON p.id_modelo = mo.id_modelo
WHERE p.fecha_captura = (SELECT MAX(p2.fecha_captura)
                         FROM precio_moto p2
                         WHERE p2.id_modelo = mo.id_modelo);
