import React from "react";

export default function Field_Floating({ id, label, children, className = "", style }) {
  return (
    <div className={`form-floating ${className}`.trim()} style={style}>
      {React.cloneElement(children, { id: id || children.props.id, placeholder: children.props.placeholder || label })}
      <label htmlFor={id || children.props.id}>{label}</label>
    </div>
  );
}
