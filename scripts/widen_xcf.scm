;; Widens a GIMP icon sheet whose icons sit in 126 px wide cells to 128 px
;; cells, layer by layer: in every cell the middle pixel column is repeated
;; twice (same as scripts/widen_icon_sheets.py does for the .dds sheets).
;; Layers, groups, names, modes and opacity are kept.
;;
;; Usage (GIMP 2.10, one file at a time):
;;   gimp-console -i -d -f --batch-interpreter plug-in-script-fu-eval -b
;;     "(begin (load \"scripts/widen_xcf.scm\")
;;      (widen-xcf \"in.xcf\" \"out.xcf\" 126 128) (gimp-quit 0))"

(define (widen-collect-layers image parent)
  ; all non-group layers, depth first
  (let* ((children (if (= parent 0)
                       (vector->list (cadr (gimp-image-get-layers image)))
                       (vector->list (cadr (gimp-item-get-children parent)))))
         (result '()))
    (for-each
      (lambda (item)
        (if (= (car (gimp-item-is-group item)) TRUE)
            (set! result (append result (widen-collect-layers image item)))
            (set! result (append result (list item)))))
      children)
    result))

(define (widen-paste-at layer x y)
  (let ((floating (car (gimp-edit-paste layer FALSE))))
    (gimp-layer-set-offsets floating x y)
    (gimp-floating-sel-anchor floating)))

(define (widen-layer image layer old-cell new-cell)
  (let* ((offsets (gimp-drawable-offsets layer))
         (layer-x (car offsets))
         (layer-y (cadr offsets))
         (layer-width (car (gimp-drawable-width layer)))
         (layer-height (car (gimp-drawable-height layer)))
         (extra (- new-cell old-cell))
         (first-cell (floor (/ layer-x old-cell)))
         (last-cell (floor (/ (+ layer-x layer-width -1) old-cell)))
         (cell-count (+ (- last-cell first-cell) 1))
         (start-x (* first-cell old-cell))
         (new-width (* cell-count new-cell))
         (lock-content (car (gimp-item-get-lock-content layer)))
         (lock-position (car (gimp-item-get-lock-position layer)))
         (cell last-cell))
    (gimp-item-set-lock-content layer FALSE)
    (gimp-item-set-lock-position layer FALSE)
    (gimp-layer-add-alpha layer)
    (gimp-layer-resize layer new-width layer-height (- layer-x start-x) 0)
    ; right to left: shift everything right of the cell's middle by extra,
    ; then fill the gap with the middle column
    (while (>= cell first-cell)
      (let* ((middle (+ (* cell old-cell) (floor (/ old-cell 2))))
             (right-edge (+ start-x new-width)))
        (gimp-image-select-rectangle image CHANNEL-OP-REPLACE
                                     middle layer-y (- right-edge middle extra) layer-height)
        (gimp-edit-cut layer)
        (widen-paste-at layer (+ middle extra) layer-y)
        (gimp-image-select-rectangle image CHANNEL-OP-REPLACE
                                     (+ middle extra) layer-y 1 layer-height)
        (gimp-edit-copy layer)
        (let ((column 0))
          (while (< column extra)
            (widen-paste-at layer (+ middle column) layer-y)
            (set! column (+ column 1)))))
      (set! cell (- cell 1)))
    (gimp-selection-none image)
    (gimp-layer-set-offsets layer (* first-cell new-cell) layer-y)
    (gimp-item-set-lock-content layer lock-content)
    (gimp-item-set-lock-position layer lock-position)))

(define (widen-xcf in-file out-file old-cell new-cell)
  (let* ((image (car (gimp-file-load RUN-NONINTERACTIVE in-file in-file)))
         (old-width (car (gimp-image-width image)))
         (columns (/ old-width old-cell)))
    (gimp-image-undo-disable image)
    (gimp-image-resize image (* columns new-cell) (car (gimp-image-height image)) 0 0)
    (for-each (lambda (layer) (widen-layer image layer old-cell new-cell))
              (widen-collect-layers image 0))
    (gimp-xcf-save 0 image 0 out-file out-file)
    (gimp-image-delete image)))
